from typing import Literal

from fastapi import APIRouter, Response

from app.api.datasets import attachment
from app.api.deps import AnalysedDataset, CurrentUser, Db
from app.services import audit_service, report_service

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/{dataset_id}")
def view(dataset: AnalysedDataset, db: Db, user: CurrentUser) -> dict:
    return report_service.build_report(db, user, dataset)


@router.get("/{dataset_id}/download")
def download(dataset: AnalysedDataset, db: Db, user: CurrentUser, format: Literal["pdf", "csv"] = "pdf") -> Response:
    report = report_service.build_report(db, user, dataset)
    content = report_service.to_pdf(report) if format == "pdf" else report_service.to_csv(report)
    audit_service.record(db, user, "report.downloaded", f"Downloaded the {format.upper()} report of version "
                         f"{report['version']}", dataset)
    db.commit()
    return attachment(content, f"DataX_{dataset.name}_v{report['version']}.{format}",
                      "application/pdf" if format == "pdf" else "text/csv")
