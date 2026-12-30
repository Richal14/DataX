import numpy as np
from fastapi import APIRouter, Response

from app.api.datasets import attachment
from app.api.deps import AnalysedDataset, CurrentUser, Db
from app.schemas.requests import RunAnomalies
from app.schemas.views import run_view
from app.services import analysis_service, audit_service, dataset_service
from app.services.iqr_service import detect_outliers
from app.services.isolation_forest_service import detect_anomalies, encodable_columns
from app.services.report_service import spreadsheet_safe
from app.utils.column_types import numeric_columns, quantity_columns

router = APIRouter(prefix="/anomalies", tags=["anomalies"])


@router.get("/{dataset_id}")
def anomalies(dataset: AnalysedDataset, db: Db, user: CurrentUser) -> dict:
    return run_view(analysis_service.latest_or_run(db, user, dataset, "anomaly"))


@router.get("/{dataset_id}/columns")
def columns(dataset: AnalysedDataset, db: Db) -> dict:
    frame = dataset_service.load_frame(db, dataset)
    return {"numeric": numeric_columns(frame), "categorical": encodable_columns(frame),
            "default": quantity_columns(frame)}


@router.post("/{dataset_id}")
def run(body: RunAnomalies, dataset: AnalysedDataset, db: Db, user: CurrentUser) -> dict:
    entry = analysis_service.run(db, user, dataset, "anomaly", body.model_dump())
    result = entry.result
    audit_service.record(db, user, "anomalies.detected",
                         f"IQR flagged {result['iqr']['flagged_rows']:,} rows, Isolation Forest "
                         f"{result['isolation_forest']['flagged_rows']:,}", dataset, **body.model_dump())
    db.commit()
    return run_view(entry)


@router.get("/{dataset_id}/flags.csv")
def export_flags(dataset: AnalysedDataset, db: Db, user: CurrentUser) -> Response:
    """Every row with its flags. Repeats the latest run, which its stored seed makes reproducible."""
    p = analysis_service.latest_or_run(db, user, dataset, "anomaly").params
    frame = dataset_service.load_frame(db, dataset)
    _, iqr = detect_outliers(frame, p["k"], p.get("iqr_columns"))
    _, forest, scores = detect_anomalies(frame, p.get("forest_columns"), p["contamination"], p["n_estimators"],
                                         p["random_state"])
    table = frame.copy()
    for label, values in (("datax_forest_score", scores), ("datax_forest_flag", forest), ("datax_iqr_flag", iqr),
                          ("datax_row", np.arange(1, len(frame) + 1))):
        table.insert(0, label, values, allow_duplicates=True)
    return attachment(spreadsheet_safe(table).to_csv(index=False).encode("utf-8-sig"),
                      f"{dataset.name}_anomaly_flags.csv", "text/csv")
