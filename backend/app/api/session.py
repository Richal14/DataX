from fastapi import APIRouter, HTTPException, Request

from app.api.deps import CurrentUser, Db
from app.core.config import get_settings
from app.core.security import create_token, new_sessions
from app.schemas.requests import UpdateSession
from app.schemas.views import user_view
from app.services import audit_service, session_service, storage_service
from app.services.quality_service import validate_weights

router = APIRouter(prefix="/session", tags=["session"])


@router.post("", status_code=201)
def start(request: Request, db: Db) -> dict:
    """Open a private session. No sign-up: the token is all a visitor needs."""
    if not new_sessions.allow(request.client.host if request.client else "", get_settings().guest_max_per_window):
        raise HTTPException(429, "Too many new visitors from this address. Wait a few minutes and try again.")
    session_service.remove_expired(db)
    user = session_service.create(db)
    return {"token": create_token(user.key, session_service.expires_at(user)), "user": user_view(user)}


@router.get("")
def current(user: CurrentUser) -> dict:
    return user_view(user)


@router.get("/storage")
def storage(db: Db, user: CurrentUser) -> dict:
    return {"used": storage_service.used(db, user), "limit": get_settings().max_storage_bytes or None}


@router.patch("")
def update(body: UpdateSession, db: Db, user: CurrentUser) -> dict:
    preferences = body.preferences.model_dump()
    preferences["weights"] = validate_weights(preferences["weights"])
    user.preferences = preferences
    audit_service.record(db, user, "settings.updated", "Changed the default analysis settings", **preferences)
    db.commit()
    return user_view(user)


@router.delete("", status_code=204)
def end(db: Db, user: CurrentUser) -> None:
    """Delete everything the visitor uploaded, with every result."""
    session_service.remove(db, user)
