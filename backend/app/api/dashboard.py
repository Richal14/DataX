from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.services.dashboard_service import overview

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("")
def dashboard(db: Db, user: CurrentUser) -> dict:
    return overview(db, user)
