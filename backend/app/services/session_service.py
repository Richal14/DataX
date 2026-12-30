"""Anonymous visitor sessions.

DataX has no accounts. A visitor's first upload creates a user row that owns their files, and a token in
their browser is the only way back to it. Rows are found by a random key, never by id: a database may
give the id of a deleted row to the next visitor.
"""
import logging
import secrets
import shutil
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import Dataset, RiskModel, User, utcnow
from app.services import dataset_service, model_store

log = logging.getLogger("datax")
GRACE = timedelta(hours=1)  # the token has certainly expired by then


def create(db: Session) -> User:
    user = User(key=secrets.token_hex(16), preferences={})
    db.add(user)
    db.commit()
    return user


def find(db: Session, key: str) -> User | None:
    return db.scalar(select(User).where(User.key == key))


def expires_at(user: User) -> datetime:
    return user.created_at + timedelta(days=get_settings().guest_days)


def remove_expired(db: Session) -> int:
    cutoff = utcnow() - timedelta(days=get_settings().guest_days) - GRACE
    expired = db.scalars(select(User).where(User.created_at < cutoff)).all()
    for user in expired:
        remove(db, user)
    return len(expired)


def remove(db: Session, user: User) -> None:
    """Delete a visitor with all rows and files that belong to them."""
    folders = [dataset_service.dataset_dir(i) for i in db.scalars(select(Dataset.id).where(Dataset.owner_id == user.id))]
    models = db.scalars(select(RiskModel).where(RiskModel.owner_id == user.id)).all()
    for model in models:
        db.expunge(model)
    db.execute(delete(User).where(User.id == user.id))  # the database cascades to everything they own
    db.commit()
    for model in models:
        model_store.delete(model)
    for folder in folders:
        try:
            shutil.rmtree(folder)
        except OSError:
            log.exception("Could not remove %s", folder)
