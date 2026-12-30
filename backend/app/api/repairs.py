from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Query
from sqlalchemy import select

from app.api.deps import AnalysedDataset, CurrentUser, Db
from app.models.entities import AuditLog
from app.schemas.requests import Decision, ProposeRepair
from app.schemas.views import audit_view, repair_view
from app.services import repair_workflow
from app.services.analysis_service import analyse_in_background

router = APIRouter(tags=["repairs"])


@router.get("/repairs")
def list_repairs(db: Db, user: CurrentUser, dataset_id: int | None = None) -> list[dict]:
    return [repair_view(r, d, with_preview=False) for r, d in repair_workflow.history(db, user, dataset_id)]


@router.get("/repairs/{repair_id}")
def get_repair(repair_id: int, db: Db, user: CurrentUser) -> dict:
    return repair_view(*repair_workflow.get_owned(db, user, repair_id))


@router.post("/datasets/{dataset_id}/repairs", status_code=201)
def propose(body: ProposeRepair, dataset: AnalysedDataset, db: Db, user: CurrentUser) -> dict:
    return repair_view(repair_workflow.propose(db, user, dataset, body.action, body.params), dataset)


@router.post("/repairs/{repair_id}/approve")
def approve(repair_id: int, body: Decision, db: Db, user: CurrentUser, tasks: BackgroundTasks) -> dict:
    repair, dataset = repair_workflow.get_owned(db, user, repair_id)
    repair_workflow.approve(db, user, repair, dataset, body.note.strip())
    tasks.add_task(analyse_in_background, dataset.id, user.id)
    return repair_view(repair, dataset)


@router.post("/repairs/{repair_id}/reject")
def reject(repair_id: int, body: Decision, db: Db, user: CurrentUser) -> dict:
    repair, dataset = repair_workflow.get_owned(db, user, repair_id)
    repair_workflow.reject(db, user, repair, dataset, body.note.strip())
    return repair_view(repair, dataset)


@router.post("/repairs/{repair_id}/rollback")
def roll_back(repair_id: int, db: Db, user: CurrentUser, tasks: BackgroundTasks) -> dict:
    repair, dataset = repair_workflow.get_owned(db, user, repair_id)
    repair_workflow.roll_back(db, user, repair, dataset)
    tasks.add_task(analyse_in_background, dataset.id, user.id)
    return repair_view(repair, dataset)


@router.get("/audit")
def audit(db: Db, user: CurrentUser, dataset_id: int | None = None,
          limit: Annotated[int, Query(ge=1, le=500)] = 100, before_id: int | None = None) -> list[dict]:
    query = select(AuditLog).where(AuditLog.owner_id == user.id).order_by(AuditLog.id.desc()).limit(limit)
    if dataset_id is not None:
        query = query.where(AuditLog.dataset_id == dataset_id)
    if before_id is not None:
        query = query.where(AuditLog.id < before_id)
    return [audit_view(entry) for entry in db.scalars(query)]
