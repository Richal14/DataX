from fastapi import APIRouter

from app.api.deps import AnalysedDataset, CurrentUser, Db
from app.schemas.views import run_view
from app.services import analysis_service

router = APIRouter(prefix="/diagnostics", tags=["diagnostics"])


@router.get("/{dataset_id}")
def diagnostics(dataset: AnalysedDataset, db: Db, user: CurrentUser) -> dict:
    return run_view(analysis_service.latest_or_run(db, user, dataset, "diagnostics"))
