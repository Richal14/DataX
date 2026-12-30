from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import AnalysedDataset, CurrentUser, Db, OwnedDataset
from app.models.entities import AnalysisRun, DatasetVersion
from app.schemas.requests import RunQuality
from app.schemas.views import run_view
from app.services import analysis_service, audit_service, dataset_service
from app.services.quality_service import validate_rules, validate_weights

router = APIRouter(prefix="/quality", tags=["quality"])


@router.get("/{dataset_id}")
def quality(dataset: AnalysedDataset, db: Db, user: CurrentUser) -> dict:
    return run_view(analysis_service.latest_or_run(db, user, dataset, "quality"))


@router.post("/{dataset_id}")
def assess(body: RunQuality, dataset: AnalysedDataset, db: Db, user: CurrentUser) -> dict:
    """Score again with other weights. Rules, when given, replace the rules saved with the dataset."""
    frame = dataset_service.load_frame(db, dataset)
    params = analysis_service.default_params("quality", dataset, user)
    if body.weights is not None:
        params["weights"] = validate_weights(body.weights)
    if body.rules is not None:
        rules = validate_rules({c: r.model_dump() for c, r in body.rules.items()}, frame)
        if rules != dataset.rules:
            dataset.rules = rules
            audit_service.record(db, user, "quality.rules_changed", "Changed the validity rules", dataset, rules=rules)
            analysis_service.run(db, user, dataset, "diagnostics", frame=frame)
        params["rules"] = rules
    entry = analysis_service.run(db, user, dataset, "quality", params, frame)
    audit_service.record(db, user, "quality.assessed", f"Quality score {entry.result['score']:.1f}", dataset,
                         weights=params["weights"])
    db.commit()
    return run_view(entry)


@router.get("/{dataset_id}/history")
def history(dataset: OwnedDataset, db: Db) -> list[dict]:
    found = db.execute(
        select(AnalysisRun, DatasetVersion.number)
        .join(DatasetVersion, DatasetVersion.id == AnalysisRun.version_id)
        .where(AnalysisRun.dataset_id == dataset.id, AnalysisRun.kind == "quality")
        .order_by(AnalysisRun.id.desc()).limit(100)).all()
    return [{"id": r.id, "score": r.result["score"], "version": number, "weights": r.params["weights"],
             "created_at": r.created_at} for r, number in reversed(found)]
