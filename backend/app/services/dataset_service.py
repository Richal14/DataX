"""Dataset storage. Originals are written once and never modified; every state is its own Parquet file."""
import hashlib
import logging
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import Conflict, InvalidInput, NotFound, TooLarge
from app.models.entities import AnalysisRun, Dataset, DatasetVersion, Repair, User
from app.services import audit_service, excel_reader, ingestion_service, storage_service
from app.services.storage_service import dataset_dir

log = logging.getLogger("datax")
CHUNK = 1024 * 1024


def original_path(dataset: Dataset) -> Path:
    return dataset_dir(dataset.id) / f"original.{dataset.file_format}"


@contextmanager
def _received(stream: BinaryIO, filename: str):
    """The upload as a temporary file, with its format, size and checksum."""
    settings = get_settings()
    file_format = ingestion_service.detect_format(filename)
    with tempfile.TemporaryDirectory(prefix="datax-") as workdir:
        temporary = Path(workdir) / f"upload.{file_format}"
        digest, size = hashlib.sha256(), 0
        with temporary.open("wb") as target:
            while chunk := stream.read(CHUNK):
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    raise TooLarge(f"The file is larger than the {settings.max_upload_mb} MB limit.")
                digest.update(chunk)
                target.write(chunk)
        if size == 0:
            raise InvalidInput("The file is empty.")
        yield temporary, file_format, size, digest.hexdigest()


def list_sheets(stream: BinaryIO, filename: str) -> list[dict]:
    """The sheets of an Excel upload. Nothing is stored."""
    if ingestion_service.detect_format(filename) not in ingestion_service.EXCEL:
        raise InvalidInput("Only Excel files have sheets to choose from.")
    with _received(stream, filename) as (path, *_):
        return excel_reader.list_sheets(path)


def create_dataset(db: Session, user: User, stream: BinaryIO, filename: str, name: str = "",
                   description: str = "", is_synthetic: bool = False, sheet: str | None = None) -> Dataset:
    """Validate and parse the upload in a temporary directory, then store it."""
    filename = Path(filename.replace("\\", "/")).name[-255:]  # a label only, never used as a path
    with _received(stream, filename) as (temporary, file_format, size, checksum):
        storage_service.require_space(db, user, size)  # before the slow part
        frame, notes = ingestion_service.read_file(temporary, file_format, sheet)

        with storage_service.lock(user):
            dataset = Dataset(owner_id=user.id, name=name.strip()[:200] or Path(filename).stem[:200],
                              description=description.strip()[:2000], original_filename=filename,
                              file_format=file_format, file_size=size, sha256=checksum,
                              is_synthetic=is_synthetic, ingestion_notes=notes, rules={})
            db.add(dataset)
            db.flush()
            directory = dataset_dir(dataset.id)
            if directory.exists():  # left over from an earlier database that reused this id
                shutil.rmtree(directory)
            directory.mkdir(parents=True)
            try:
                shutil.copyfile(temporary, original_path(dataset))
                version = add_version(db, dataset, frame, "Original upload", parent_id=None)
                storage_service.require_space(db, user, storage_service.size_of(directory), written=True)
                dataset.current_version_id = version.id
                audit_service.record(db, user, "dataset.uploaded", f"Uploaded {filename}", dataset,
                                     rows=len(frame), columns=frame.shape[1], sha256=dataset.sha256)
                db.commit()
            except Exception:
                db.rollback()
                shutil.rmtree(directory, ignore_errors=True)
                raise
    return dataset


def add_version(db: Session, dataset: Dataset, frame: pd.DataFrame, label: str,
                parent_id: int | None) -> DatasetVersion:
    latest = db.scalar(select(func.max(DatasetVersion.number)).where(DatasetVersion.dataset_id == dataset.id))
    number = (latest or 0) + 1
    version = DatasetVersion(dataset_id=dataset.id, number=number, parent_id=parent_id, label=label[:255],
                             filename=f"v{number}.parquet", row_count=len(frame), column_count=frame.shape[1])
    db.add(version)
    db.flush()
    frame.reset_index(drop=True).to_parquet(dataset_dir(dataset.id) / version.filename, index=False)
    return version


def get_owned(db: Session, user: User, dataset_id: int) -> Dataset:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None or dataset.owner_id != user.id:  # same answer, so other users' ids stay unknown
        raise NotFound("Dataset not found.")
    return dataset


def get_version(db: Session, dataset: Dataset, version_id: int | None = None) -> DatasetVersion:
    version = db.get(DatasetVersion, version_id or dataset.current_version_id)
    if version is None or version.dataset_id != dataset.id:
        raise NotFound("Dataset version not found.")
    return version


def load_frame(db: Session, dataset: Dataset, version_id: int | None = None) -> pd.DataFrame:
    version = get_version(db, dataset, version_id)
    path = dataset_dir(dataset.id) / version.filename
    if not path.exists():
        raise NotFound(f"The stored data of version {version.number} is missing on disk.")
    return pd.read_parquet(path)


def delete_dataset(db: Session, user: User, dataset: Dataset) -> None:
    if dataset.status == "processing":
        raise Conflict("The dataset is still being analysed. Try again when it has finished.")
    audit_service.record(db, user, "dataset.deleted", f"Deleted {dataset.original_filename}", dataset)
    for entity in (AnalysisRun, Repair, DatasetVersion):
        db.query(entity).filter(entity.dataset_id == dataset.id).delete()
    db.delete(dataset)
    db.commit()
    try:
        shutil.rmtree(dataset_dir(dataset.id))
    except OSError:
        log.exception("Could not remove the files of deleted dataset %s", dataset.id)
