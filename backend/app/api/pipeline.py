import time
import uuid

import pandas as pd
from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import AnalysedDataset, CurrentUser, Db
from app.core.errors import InvalidInput, NotFound, TooLarge
from app.models.entities import PipelineGraph, RiskModel
from app.schemas.requests import SaveGraph, ScoreDataset, ScoreSingle, TrainModel
from app.schemas.views import graph_view, model_view, run_view
from app.services import (analysis_service, audit_service, dataset_service, model_store, pipeline_graph_service,
                          pipeline_risk_service, storage_service)

router = APIRouter(prefix="/pipeline", tags=["pipeline"])


def _model(db: Db, user: CurrentUser, model_id: int) -> RiskModel:
    model = db.get(RiskModel, model_id)
    if model is None or model.owner_id != user.id:
        raise NotFound("Risk model not found.")
    return model


def _graph(db: Db, user: CurrentUser, graph_id: int) -> PipelineGraph:
    graph = db.get(PipelineGraph, graph_id)
    if graph is None or graph.owner_id != user.id:
        raise NotFound("Pipeline graph not found.")
    return graph


@router.get("/setup/{dataset_id}")
def setup(dataset: AnalysedDataset, db: Db) -> dict:
    return pipeline_risk_service.suggest_setup(dataset_service.load_frame(db, dataset))


@router.get("/models")
def list_models(db: Db, user: CurrentUser) -> dict:
    found = db.scalars(select(RiskModel).where(RiskModel.owner_id == user.id).order_by(RiskModel.id.desc()))
    models = [model_view(m) for m in found]
    return {"models": models, "message": None if models else pipeline_risk_service.HISTORY_REQUIRED}


@router.post("/models", status_code=201)
def train(body: TrainModel, db: Db, user: CurrentUser) -> dict:
    dataset = dataset_service.get_owned(db, user, body.dataset_id)
    frame = dataset_service.load_frame(db, dataset)
    started = time.perf_counter()
    artifact, evaluation = pipeline_risk_service.train(frame, **body.model_dump(exclude={"dataset_id", "name"}))
    evaluation["dataset_rows"], evaluation["dataset_columns"] = frame.shape
    model = RiskModel(owner_id=user.id, dataset_id=dataset.id, dataset_name=dataset.name, name=body.name.strip() or "Model",
                      is_synthetic=dataset.is_synthetic, config=artifact["config"], evaluation=evaluation,
                      filename=f"{uuid.uuid4().hex}.joblib",
                      duration_ms=round(1000 * (time.perf_counter() - started)))
    with storage_service.lock(user):
        db.add(model)
        db.flush()
        model_store.save(model, artifact)
        try:
            storage_service.require_space(db, user, storage_service.size_of(model_store.path(model)), written=True)
        except TooLarge:
            db.rollback()
            model_store.delete(model)
            raise
        audit_service.record(db, user, "model.trained", f"Trained '{model.name}' on {evaluation['train_runs']:,} runs",
                             dataset, precision=evaluation["precision"], recall=evaluation["recall"],
                             roc_auc=evaluation["roc_auc"], synthetic=dataset.is_synthetic)
        db.commit()
    return model_view(model)


@router.delete("/models/{model_id}", status_code=204)
def delete_model(model_id: int, db: Db, user: CurrentUser) -> None:
    model = _model(db, user, model_id)
    for entry in pipeline_graph_service.scoring_runs(db, user):
        if entry.params.get("model_id") == model.id:
            db.delete(entry)
    audit_service.record(db, user, "model.deleted", f"Deleted '{model.name}'")
    db.delete(model)
    db.commit()
    model_store.delete(model)


@router.post("/models/{model_id}/score")
def score_dataset(model_id: int, body: ScoreDataset, db: Db, user: CurrentUser) -> dict:
    model = _model(db, user, model_id)
    dataset = dataset_service.get_owned(db, user, body.dataset_id)
    started = time.perf_counter()
    result = pipeline_risk_service.score_runs(model_store.load(model), dataset_service.load_frame(db, dataset),
                                              body.group_column)
    result["includes_training_data"] = dataset.id == model.dataset_id
    result["is_synthetic"] = model.is_synthetic or dataset.is_synthetic
    params = {"model_id": model.id, "model_name": model.name, "group_column": body.group_column}
    entry = analysis_service.store(db, user, dataset, dataset.current_version_id, "risk", params, result, started)
    audit_service.record(db, user, "risk.scored", f"{result['elevated']:,} of {result['runs']:,} runs are at or above "
                         f"the threshold of '{model.name}'", dataset)
    db.commit()
    return run_view(entry)


@router.post("/models/{model_id}/score-one")
def score_one(model_id: int, body: ScoreSingle, db: Db, user: CurrentUser) -> dict:
    """Risk for one run entered by hand."""
    model = _model(db, user, model_id)
    config = model.config
    unknown = set(body.values) - set(config["features"])
    if unknown:
        raise InvalidInput(f"Unknown inputs: {', '.join(sorted(unknown))}.")
    row: dict = {}
    for name in config["features"]:
        value = body.values.get(name)
        if name in config["numeric_features"]:
            try:
                row[name] = pd.Series([None if value in (None, "") else float(value)], dtype="float64")
            except ValueError as exc:
                raise InvalidInput(f"'{name}' must be a number.") from exc
        else:
            row[name] = pd.Series([None if value in (None, "") else str(value)], dtype="str")
    result = pipeline_risk_service.score_runs(model_store.load(model), pd.DataFrame(row))
    unseen = [c for c in config["encoded_features"]
              if body.values.get(c) not in (None, "") and str(body.values[c]) not in config["levels"][c]]
    return {"risk": result["records"][0]["_risk"], "elevated": result["records"][0]["_elevated"],
            "threshold": config["threshold"], "unseen_values": unseen, "note": result["note"]}


@router.get("/scores")
def latest_scores(db: Db, user: CurrentUser) -> list[dict]:
    """The newest scoring of each dataset."""
    newest = {}
    for entry in pipeline_graph_service.scoring_runs(db, user):
        newest.setdefault(entry.dataset_id, entry)
    return [run_view(e) for e in newest.values()]


@router.get("/graphs")
def list_graphs(db: Db, user: CurrentUser) -> list[dict]:
    return [graph_view(g) for g in db.scalars(
        select(PipelineGraph).where(PipelineGraph.owner_id == user.id).order_by(PipelineGraph.id))]


@router.post("/graphs", status_code=201)
def create_graph(body: SaveGraph, db: Db, user: CurrentUser) -> dict:
    graph = PipelineGraph(owner_id=user.id)
    db.add(graph)
    return _save(db, user, graph, body)


@router.put("/graphs/{graph_id}")
def update_graph(graph_id: int, body: SaveGraph, db: Db, user: CurrentUser) -> dict:
    return _save(db, user, _graph(db, user, graph_id), body)


def _save(db: Db, user: CurrentUser, graph: PipelineGraph, body: SaveGraph) -> dict:
    data = body.model_dump()
    with db.no_autoflush:
        pipeline_graph_service.validate(db, user, data["nodes"], data["edges"], data["history"])
    graph.name, graph.nodes, graph.edges = data["name"].strip() or "Pipeline", data["nodes"], data["edges"]
    graph.history = data["history"] or {}
    audit_service.record(db, user, "pipeline.saved", f"Saved the pipeline graph '{graph.name}'")
    db.commit()
    return graph_view(graph)


@router.delete("/graphs/{graph_id}", status_code=204)
def delete_graph(graph_id: int, db: Db, user: CurrentUser) -> None:
    graph = _graph(db, user, graph_id)
    audit_service.record(db, user, "pipeline.deleted", f"Deleted the pipeline graph '{graph.name}'")
    db.delete(graph)
    db.commit()


@router.get("/graphs/{graph_id}/status")
def graph_status(graph_id: int, db: Db, user: CurrentUser) -> dict:
    return pipeline_graph_service.node_status(db, user, _graph(db, user, graph_id))
