"""How much a visitor keeps on disk, and the optional limit on it.

Usage is measured from the files themselves, so it cannot drift from what is really stored.
"""
import threading
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import TooLarge
from app.models.entities import Dataset, RiskModel, User
from app.services import model_store

MB = 1024 * 1024
_locks = [threading.Lock() for _ in range(64)]  # enough, because the server runs as one process


def lock(user: User) -> threading.Lock:
    """Hold this from before the first database change until the commit, so that parallel requests of one
    visitor cannot each find the same space free."""
    return _locks[user.id % len(_locks)]


def dataset_dir(dataset_id: int) -> Path:
    return get_settings().storage_dir / "datasets" / str(dataset_id)


def size_of(path: Path) -> int:
    """Bytes in a file, or in the files directly inside a folder. Missing ones count as nothing."""
    try:
        return sum(size_of(p) for p in path.iterdir()) if path.is_dir() else path.stat().st_size
    except FileNotFoundError:
        return 0


def used(db: Session, user: User) -> int:
    datasets = db.scalars(select(Dataset.id).where(Dataset.owner_id == user.id))
    models = db.scalars(select(RiskModel).where(RiskModel.owner_id == user.id))
    return sum(size_of(dataset_dir(i)) for i in datasets) + sum(size_of(model_store.path(m)) for m in models)


def _text(size: int) -> str:
    return f"{size / MB:.1f} MB" if size >= MB / 10 else "less than 0.1 MB"


def require_space(db: Session, user: User, needed: int, *, written: bool = False) -> None:
    """Refuse when `needed` bytes do not fit. `written` says that they are on disk already."""
    limit = get_settings().max_storage_bytes
    if not limit:
        return
    before = used(db, user) - (needed if written else 0)
    if before + needed > limit:
        left = max(0, limit - before)
        raise TooLarge(f"There is not enough space. This needs {_text(needed)}, and you have "
                       f"{_text(left) if left else 'nothing'} left of your {get_settings().max_storage_mb:g} MB. "
                       "Delete a dataset or risk model you no longer need, then try again.")
