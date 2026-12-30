"""The review workflow around repairs: propose, approve, reject, roll back.

State changes use guarded UPDATE statements, so two simultaneous decisions cannot both succeed.
"""
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound, TooLarge
from app.models.entities import Dataset, Repair, User, utcnow
from app.services import audit_service, dataset_service, repair_service, storage_service
from app.services.analysis_service import preferences


def get_owned(db: Session, user: User, repair_id: int) -> tuple[Repair, Dataset]:
    repair = db.get(Repair, repair_id)
    if repair is None or repair.owner_id != user.id:
        raise NotFound("Repair not found.")
    return repair, dataset_service.get_owned(db, user, repair.dataset_id)


def propose(db: Session, user: User, dataset: Dataset, action: str, params: dict) -> Repair:
    """Compute the outcome and store it as a pending proposal. The data is not changed."""
    before = dataset_service.load_frame(db, dataset)
    after = repair_service.apply_repair(before, action, params)
    preview = repair_service.build_preview(before, after, preferences(user)["weights"], dataset.rules or {})
    if not preview["has_effect"]:
        raise Conflict("This repair would not change anything in the current version.")
    repair = Repair(owner_id=user.id, dataset_id=dataset.id, base_version_id=dataset.current_version_id,
                    action=action, params=params, title=repair_service.describe(action, params)[:255],
                    preview=preview)
    db.add(repair)
    db.flush()
    audit_service.record(db, user, "repair.proposed", repair.title, dataset, repair_id=repair.id,
                         repair_action=action, params=params)
    db.commit()
    return repair


def _transition(db: Session, repair: Repair, expected: str, **values) -> None:
    changed = db.execute(update(Repair).where(Repair.id == repair.id, Repair.status == expected)
                         .values(**values).execution_options(synchronize_session=False)).rowcount
    if changed != 1:
        db.rollback()
        raise Conflict("This repair has already been decided.")


def _move_current(db: Session, dataset: Dataset, expected: int, target: int) -> None:
    changed = db.execute(update(Dataset).where(Dataset.id == dataset.id, Dataset.current_version_id == expected)
                         .values(current_version_id=target, status="processing")
                         .execution_options(synchronize_session=False)).rowcount
    if changed != 1:
        db.rollback()
        raise Conflict("The dataset has changed since this repair was previewed. Create a new preview.")


def approve(db: Session, user: User, repair: Repair, dataset: Dataset, note: str) -> None:
    with storage_service.lock(user):
        _approve(db, user, repair, dataset, note)
    db.refresh(repair)
    db.refresh(dataset)


def _approve(db: Session, user: User, repair: Repair, dataset: Dataset, note: str) -> None:
    _transition(db, repair, "pending", status="approved", decided_at=utcnow(), note=note)
    if dataset.current_version_id != repair.base_version_id:
        db.rollback()
        raise Conflict("The dataset has changed since this repair was previewed. Create a new preview.")
    before = dataset_service.load_frame(db, dataset, repair.base_version_id)
    after = repair_service.apply_repair(before, repair.action, repair.params)
    version = dataset_service.add_version(db, dataset, after, repair.title, parent_id=repair.base_version_id)
    stored = storage_service.dataset_dir(dataset.id) / version.filename
    try:
        storage_service.require_space(db, user, storage_service.size_of(stored), written=True)
    except TooLarge:
        db.rollback()  # the repair stays pending, so it can be approved once there is space
        stored.unlink(missing_ok=True)
        raise
    _move_current(db, dataset, repair.base_version_id, version.id)
    db.execute(update(Repair).where(Repair.id == repair.id).values(result_version_id=version.id)
               .execution_options(synchronize_session=False))
    audit_service.record(db, user, "repair.approved", repair.title, dataset, repair_id=repair.id, note=note,
                         new_version=version.number, changed_cells=repair.preview["changed_cells"],
                         removed_rows=repair.preview["removed_rows"])
    db.commit()


def reject(db: Session, user: User, repair: Repair, dataset: Dataset, note: str) -> None:
    _transition(db, repair, "pending", status="rejected", decided_at=utcnow(), note=note)
    audit_service.record(db, user, "repair.rejected", repair.title, dataset, repair_id=repair.id, note=note)
    db.commit()
    db.refresh(repair)


def roll_back(db: Session, user: User, repair: Repair, dataset: Dataset) -> None:
    """Return to the version before the repair. Only the newest applied repair is eligible."""
    if repair.status == "approved" and repair.result_version_id != dataset.current_version_id:
        raise Conflict("Only the most recent repair can be rolled back. Roll back later repairs first.")
    base = dataset_service.get_version(db, dataset, repair.base_version_id)
    dataset_service.load_frame(db, dataset, base.id)  # proves that the earlier state is still readable
    _transition(db, repair, "approved", status="rolled_back", rolled_back_at=utcnow())
    _move_current(db, dataset, repair.result_version_id, base.id)
    audit_service.record(db, user, "repair.rolled_back", repair.title, dataset, repair_id=repair.id,
                         restored_version=base.number)
    db.commit()
    db.refresh(repair)
    db.refresh(dataset)


def history(db: Session, user: User, dataset_id: int | None = None) -> list[tuple[Repair, Dataset]]:
    query = (select(Repair, Dataset).join(Dataset, Dataset.id == Repair.dataset_id)
             .where(Repair.owner_id == user.id).order_by(Repair.id.desc()))
    if dataset_id is not None:
        query = query.where(Repair.dataset_id == dataset_id)
    return [(r, d) for r, d in db.execute(query.limit(200))]
