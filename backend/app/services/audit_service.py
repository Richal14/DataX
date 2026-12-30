"""Append-only audit trail."""
from sqlalchemy.orm import Session

from app.models.entities import AuditLog, Dataset, User


def record(db: Session, user: User, action: str, message: str, dataset: Dataset | None = None,
           **detail) -> None:
    """Add an entry to the current transaction, so it commits together with the change it describes."""
    db.add(AuditLog(owner_id=user.id, action=action, message=message, detail=detail,
                    dataset_id=dataset.id if dataset else None, dataset_name=dataset.name if dataset else None))
