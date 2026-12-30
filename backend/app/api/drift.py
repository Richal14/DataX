import time

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import CurrentUser, Db
from app.core.errors import Conflict, InvalidInput, NotFound
from app.models.entities import AnalysisRun, Dataset
from app.schemas.requests import RunDrift
from app.schemas.views import run_view
from app.services import analysis_service, audit_service, dataset_service, drift_service

router = APIRouter(prefix="/drift", tags=["drift"])


@router.post("")
def compare(body: RunDrift, db: Db, user: CurrentUser) -> dict:
    current = dataset_service.get_owned(db, user, body.current_dataset_id)
    if current.status == "processing":
        raise Conflict("The dataset is still being analysed. Try again in a moment.")
    if (body.reference_dataset_id is None) == (body.time_column is None):
        raise InvalidInput("Choose either a reference dataset or a time column to split on.")
    started = time.perf_counter()
    frame = dataset_service.load_frame(db, current)
    params = body.model_dump() | {"current_name": current.name}
    if body.reference_dataset_id is not None:
        if body.reference_dataset_id == current.id:
            raise InvalidInput("Choose two different datasets, or split one dataset by time.")
        reference = dataset_service.get_owned(db, user, body.reference_dataset_id)
        result = drift_service.detect_drift(dataset_service.load_frame(db, reference), frame, body.columns)
        params |= {"mode": "datasets", "reference_name": reference.name,
                   "reference_version_id": reference.current_version_id}
    else:
        before, after, split = drift_service.split_by_time(frame, body.time_column, body.cutoff)
        shared = [c for c in frame.columns if c != body.time_column]
        result = drift_service.detect_drift(before[shared], after[shared], body.columns)
        result["split"] = split
        params |= {"mode": "time", "reference_name": f"{current.name} before {split['cutoff']}"}
    entry = analysis_service.store(db, user, current, current.current_version_id, "drift", params, result, started)
    audit_service.record(db, user, "drift.compared",
                         f"{result['drifted']} of {len(result['features'])} features show moderate or high drift "
                         f"against {params['reference_name']}", current)
    db.commit()
    return run_view(entry)


@router.get("")
def list_runs(db: Db, user: CurrentUser) -> list[dict]:
    found = db.execute(select(AnalysisRun, Dataset.name).join(Dataset, Dataset.id == AnalysisRun.dataset_id)
                       .where(AnalysisRun.owner_id == user.id, AnalysisRun.kind == "drift")
                       .order_by(AnalysisRun.id.desc()).limit(50)).all()
    return [{"id": r.id, "dataset_name": name, "reference_name": r.params["reference_name"],
             "drifted": r.result["drifted"], "features": len(r.result["features"]), "created_at": r.created_at}
            for r, name in found]


@router.get("/{run_id}")
def get_run(run_id: int, db: Db, user: CurrentUser) -> dict:
    entry = db.get(AnalysisRun, run_id)
    if entry is None or entry.owner_id != user.id or entry.kind != "drift":
        raise NotFound("Drift comparison not found.")
    return run_view(entry)
