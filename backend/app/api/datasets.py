import re
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, File, Form, Query, Response, UploadFile
from sqlalchemy import select

from app.api.deps import AnalysedDataset, CurrentUser, Db, OwnedDataset
from app.core.config import get_settings
from app.core.errors import NotFound
from app.models.entities import Dataset, DatasetVersion
from app.schemas.requests import UpdateDataset
from app.schemas.views import dataset_view, version_view
from app.services import analysis_service, audit_service, dataset_service
from app.services.ingestion_service import FORMATS
from app.utils.values import records

router = APIRouter(prefix="/datasets", tags=["datasets"])

SAMPLES = {
    "synthetic_customers.csv": "Customer records with injected missing values, duplicates, mixed types, "
                               "inconsistent spellings and extreme values.",
    "synthetic_orders_reference.json": "Orders from a baseline period. Use as the reference in Data Drift.",
    "synthetic_orders_current.json": "Orders from a later period with shifted amounts and channels.",
    "synthetic_sensors.parquet": "Sensor readings with injected multivariate anomalies.",
    "synthetic_pipeline_runs.csv": "Pipeline execution history with a simulated failure label.",
}


def _view(db: Db, dataset: Dataset) -> dict:
    quality = analysis_service.latest(db, dataset, "quality")
    version = db.get(DatasetVersion, dataset.current_version_id) if dataset.current_version_id else None
    return dataset_view(dataset, version, quality.result["score"] if quality else None,
                        analysis_service.last_analysed(db, dataset))


def _store(db: Db, user: CurrentUser, tasks: BackgroundTasks, stream, filename: str, **details) -> dict:
    dataset = dataset_service.create_dataset(db, user, stream, filename, **details)
    tasks.add_task(analysis_service.analyse_in_background, dataset.id, user.id)
    return _view(db, dataset)


@router.get("/limits")
def limits() -> dict:
    """Public: the start page shows these before anyone has a session."""
    s = get_settings()
    return {"max_upload_mb": s.max_upload_mb, "max_storage_mb": s.max_storage_mb, "max_rows": s.max_rows, "max_columns": s.max_columns,
            "guest_days": s.guest_days, "temporary_storage": s.temporary_storage,
            "formats": list(FORMATS)}


@router.get("/samples")
def samples(user: CurrentUser) -> list[dict]:
    folder = get_settings().sample_dir
    return [{"name": name, "description": text, "size": (folder / name).stat().st_size}
            for name, text in SAMPLES.items() if (folder / name).is_file()]


@router.post("/samples/{name}", status_code=201)
def load_sample(name: str, db: Db, user: CurrentUser, tasks: BackgroundTasks) -> dict:
    path = get_settings().sample_dir / name
    if name not in SAMPLES or not path.is_file():
        raise NotFound("Sample not found.")
    with path.open("rb") as stream:
        return _store(db, user, tasks, stream, name, description=SAMPLES[name], is_synthetic=True)


@router.get("")
def list_datasets(db: Db, user: CurrentUser) -> list[dict]:
    rows = db.scalars(select(Dataset).where(Dataset.owner_id == user.id).order_by(Dataset.id.desc()))
    return [_view(db, d) for d in rows]


@router.post("", status_code=201)
def upload(db: Db, user: CurrentUser, tasks: BackgroundTasks, file: Annotated[UploadFile, File()],
           name: Annotated[str, Form()] = "", description: Annotated[str, Form()] = "",
           is_synthetic: Annotated[bool, Form()] = False, sheet: Annotated[str | None, Form()] = None) -> dict:
    return _store(db, user, tasks, file.file, file.filename or "upload", name=name, description=description,
                  is_synthetic=is_synthetic, sheet=sheet or None)


@router.post("/sheets")
def sheets(_: CurrentUser, file: Annotated[UploadFile, File()]) -> list[dict]:
    """List the sheets of an Excel file so that one can be chosen. The file is not kept."""
    return dataset_service.list_sheets(file.file, file.filename or "upload")


@router.get("/{dataset_id}")
def get_dataset(dataset: OwnedDataset, db: Db) -> dict:
    return _view(db, dataset)


@router.patch("/{dataset_id}")
def update_dataset(body: UpdateDataset, dataset: OwnedDataset, db: Db, user: CurrentUser) -> dict:
    if body.name is not None and body.name.strip():
        dataset.name = body.name.strip()
    if body.description is not None:
        dataset.description = body.description.strip()
    audit_service.record(db, user, "dataset.updated", "Changed the name or description", dataset)
    db.commit()
    return _view(db, dataset)


@router.delete("/{dataset_id}", status_code=204)
def delete_dataset(dataset: OwnedDataset, db: Db, user: CurrentUser) -> None:
    dataset_service.delete_dataset(db, user, dataset)


@router.post("/{dataset_id}/analyse", status_code=202)
def analyse(dataset: AnalysedDataset, db: Db, user: CurrentUser, tasks: BackgroundTasks) -> dict:
    """Repeat the full analysis, for example after an interruption."""
    dataset.status = "processing"
    db.commit()
    tasks.add_task(analysis_service.analyse_in_background, dataset.id, user.id)
    return _view(db, dataset)


@router.get("/{dataset_id}/rows")
def rows(dataset: OwnedDataset, db: Db, offset: Annotated[int, Query(ge=0)] = 0,
         limit: Annotated[int, Query(ge=1, le=200)] = 25, version_id: int | None = None,
         only: Literal["all", "missing", "duplicates"] = "all") -> dict:
    frame = dataset_service.load_frame(db, dataset, version_id)
    if only == "missing":
        frame = frame[frame.isna().any(axis=1)]
    elif only == "duplicates":  # every member of a duplicate group, so copies can be compared
        frame = frame[frame.duplicated(keep=False)]
    return {"total": len(frame), "columns": list(frame.columns), "dtypes": [str(t) for t in frame.dtypes],
            "rows": records(frame.iloc[offset:offset + limit])}


@router.get("/{dataset_id}/duplicates")
def duplicates(dataset: OwnedDataset, db: Db) -> dict:
    """Repeated rows, each with the row number of the first occurrence it repeats."""
    frame = dataset_service.load_frame(db, dataset)
    groups = frame[frame.duplicated(keep=False)]
    first = groups.groupby(list(frame.columns), dropna=False, sort=False).ngroup()
    origin = {}
    for index, group in first.items():
        origin.setdefault(group, index)
    repeated = frame[frame.duplicated(keep="first")]
    return {"total": len(repeated), "columns": list(frame.columns),
            "rows": [{**r, "_first": int(origin[first[r["_row"] - 1]]) + 1} for r in records(repeated.head(500))]}


@router.get("/{dataset_id}/versions")
def versions(dataset: OwnedDataset, db: Db) -> list[dict]:
    found = db.scalars(select(DatasetVersion).where(DatasetVersion.dataset_id == dataset.id)
                       .order_by(DatasetVersion.number.desc()))
    return [version_view(v, dataset.current_version_id) for v in found]


def attachment(content: bytes, filename: str, media_type: str) -> Response:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", filename).strip("_") or "download"
    return Response(content, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{safe}"'})


@router.get("/{dataset_id}/original")
def download_original(dataset: OwnedDataset) -> Response:
    path = dataset_service.original_path(dataset)
    if not path.is_file():
        raise NotFound("The original file is missing on disk.")
    return attachment(path.read_bytes(), dataset.original_filename, "application/octet-stream")


@router.get("/{dataset_id}/download")
def download_version(dataset: OwnedDataset, db: Db, user: CurrentUser,
                     format: Literal["csv", "json", "parquet"] = "csv", version_id: int | None = None) -> Response:
    version = dataset_service.get_version(db, dataset, version_id)
    frame = dataset_service.load_frame(db, dataset, version.id)
    if format == "csv":
        content, media = frame.to_csv(index=False).encode("utf-8-sig"), "text/csv"
    elif format == "json":
        content = frame.to_json(orient="records", date_format="iso", force_ascii=False, double_precision=15).encode()
        media = "application/json"
    else:
        content, media = frame.to_parquet(index=False), "application/vnd.apache.parquet"
    audit_service.record(db, user, "dataset.downloaded", f"Downloaded version {version.number} as {format}", dataset)
    db.commit()
    return attachment(content, f"{dataset.name}_v{version.number}.{format}", media)
