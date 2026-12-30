"""Pipeline dependency graphs: structural checks and status derived from execution records.

The graph is a visualisation. DataX neither runs nor schedules the pipelines it shows.
"""
from graphlib import CycleError, TopologicalSorter

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import InvalidInput, NotFound
from app.models.entities import AnalysisRun, Dataset, PipelineGraph, RiskModel, User
from app.services import analysis_service, dataset_service, model_store
from app.services.pipeline_risk_service import vote_fraction
from app.services.isolation_forest_service import feature_matrix
from app.utils.column_types import order_key
from app.utils.values import cell, number


def validate(db: Session, user: User, nodes: list[dict], edges: list[dict], history: dict | None) -> None:
    ids = [n["id"] for n in nodes]
    if len(ids) != len(set(ids)):
        raise InvalidInput("Node ids must be unique.")
    predecessors: dict[str, set[str]] = {i: set() for i in ids}
    for edge in edges:
        if edge["source"] not in predecessors or edge["target"] not in predecessors:
            raise InvalidInput("A connection refers to a node that does not exist.")
        predecessors[edge["target"]].add(edge["source"])
    try:
        TopologicalSorter(predecessors).prepare()
    except CycleError as exc:
        raise InvalidInput("The connections form a cycle. A pipeline must flow in one direction.") from exc
    for node in nodes:
        if node.get("dataset_id") is not None:
            dataset_service.get_owned(db, user, node["dataset_id"])
    if history:
        dataset = dataset_service.get_owned(db, user, history["dataset_id"])
        frame = dataset_service.load_frame(db, dataset)
        for key in ("pipeline_column", "status_column", "time_column"):
            if history.get(key) and history[key] not in frame.columns:
                raise InvalidInput(f"'{history[key]}' is not a column of {dataset.name}.")
        if history.get("model_id") is not None:
            model = db.get(RiskModel, history["model_id"])
            if model is None or model.owner_id != user.id:
                raise NotFound("Risk model not found.")


def node_status(db: Session, user: User, graph: PipelineGraph) -> dict:
    """Status per node id. Nodes without supporting records are reported as such, never guessed."""
    warnings: list[str] = []
    runs = _pipeline_runs(db, user, graph.history, warnings) if graph.history else {}
    status = {}
    for node in graph.nodes:
        entry: dict = {}
        if node.get("dataset_id") is not None:
            dataset = db.get(Dataset, node["dataset_id"])
            if dataset is not None and dataset.owner_id == user.id:
                quality = analysis_service.latest(db, dataset, "quality")
                entry["dataset"] = {"id": dataset.id, "name": dataset.name, "status": dataset.status,
                                    "score": quality.result["score"] if quality else None}
        if node.get("pipeline"):
            entry["runs"] = runs.get(node["pipeline"])
        status[node["id"]] = entry
    return {"nodes": status, "pipelines": sorted(runs), "warnings": warnings,
            "has_history": bool(graph.history) and bool(runs)}


def _pipeline_runs(db: Session, user: User, history: dict, warnings: list[str]) -> dict[str, dict]:
    dataset = db.get(Dataset, history["dataset_id"])
    if dataset is None or dataset.owner_id != user.id:
        warnings.append("The linked execution history no longer exists.")
        return {}
    frame = dataset_service.load_frame(db, dataset)
    needed = [history[k] for k in ("pipeline_column", "status_column", "time_column") if history.get(k)]
    absent = [c for c in needed if c not in frame.columns]
    if absent:
        warnings.append(f"The execution history no longer has these columns: {', '.join(absent)}.")
        return {}
    risk = None
    if history.get("model_id") is not None:
        model = db.get(RiskModel, history["model_id"])
        if model is None:
            warnings.append("The linked risk model no longer exists.")
        else:
            config = model.config
            if all(c in frame.columns for c in config["features"]):
                artifact = model_store.load(model)
                risk = vote_fraction(artifact["model"], feature_matrix(
                    frame, config["numeric_features"], config["encoded_features"]))
            else:
                warnings.append("The execution history lacks inputs that the risk model needs.")
    table = pd.DataFrame({
        "pipeline": frame[history["pipeline_column"]].map(lambda v: None if pd.isna(v) else str(cell(v))).astype(object),
        "status": frame[history["status_column"]].map(lambda v: None if pd.isna(v) else str(cell(v))).astype(object),
        "order": order_key(frame[history["time_column"]]) if history.get("time_column") else range(len(frame)),
        "time": frame[history["time_column"]].map(cell).astype(object) if history.get("time_column") else None,
    })
    table["risk"] = risk
    result = {}
    for name, part in table.dropna(subset=["pipeline", "status", "order"]).groupby("pipeline"):
        part = part.sort_values("order", kind="stable")
        failed = part["status"] == history["failure_value"]
        last = part.iloc[-1]
        result[name] = {
            "total": len(part), "failures": int(failed.sum()), "failure_rate": number(failed.mean(), 4),
            "last_failed": bool(failed.iloc[-1]), "last_status": last["status"],
            "last_time": last["time"] if history.get("time_column") else None,
            "latest_risk": number(last["risk"], 4) if risk is not None else None,
            "risk_elevated": bool(last["risk"] >= model.config["threshold"]) if risk is not None else None,
        }
    return result


def scoring_runs(db: Session, user: User) -> list[AnalysisRun]:
    return list(db.scalars(select(AnalysisRun).where(AnalysisRun.owner_id == user.id, AnalysisRun.kind == "risk")
                           .order_by(AnalysisRun.id.desc())))
