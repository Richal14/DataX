"""Response shapes for stored entities."""
from datetime import UTC, datetime

from app.core.config import get_settings
from app.models.entities import (AnalysisRun, AuditLog, Dataset, DatasetVersion, PipelineGraph, Repair,
                                 RiskModel, User)
from app.services.analysis_service import preferences
from app.services.session_service import expires_at


def as_utc(moment: datetime | None) -> datetime | None:
    return moment.replace(tzinfo=UTC) if moment and moment.tzinfo is None else moment


def user_view(user: User) -> dict:
    return {"id": user.id, "preferences": preferences(user), "expires_at": expires_at(user),
            "temporary_storage": get_settings().temporary_storage}


def version_view(version: DatasetVersion, current_id: int | None) -> dict:
    return {"id": version.id, "number": version.number, "label": version.label, "rows": version.row_count,
            "columns": version.column_count, "parent_id": version.parent_id,
            "is_current": version.id == current_id, "created_at": version.created_at}


def dataset_view(dataset: Dataset, version: DatasetVersion | None, score: float | None = None,
                 analysed_at: datetime | None = None) -> dict:
    return {
        "id": dataset.id, "name": dataset.name, "description": dataset.description,
        "original_filename": dataset.original_filename, "file_format": dataset.file_format,
        "file_size": dataset.file_size, "sha256": dataset.sha256, "is_synthetic": dataset.is_synthetic,
        "status": dataset.status, "error": dataset.error, "ingestion_notes": dataset.ingestion_notes,
        "rules": dataset.rules, "created_at": dataset.created_at, "quality_score": score,
        "rows": version.row_count if version else None, "columns": version.column_count if version else None,
        "version": version.number if version else None, "current_version_id": dataset.current_version_id,
        "analysed_at": as_utc(analysed_at),
    }


def run_view(entry: AnalysisRun) -> dict:
    return {"id": entry.id, "dataset_id": entry.dataset_id, "version_id": entry.version_id, "kind": entry.kind,
            "params": entry.params, "result": entry.result, "duration_ms": entry.duration_ms,
            "created_at": entry.created_at}


def repair_view(repair: Repair, dataset: Dataset, with_preview: bool = True) -> dict:
    view = {
        "id": repair.id, "dataset_id": repair.dataset_id, "dataset_name": dataset.name, "action": repair.action,
        "params": repair.params, "title": repair.title, "status": repair.status, "note": repair.note,
        "base_version_id": repair.base_version_id, "result_version_id": repair.result_version_id,
        "is_stale": repair.status == "pending" and repair.base_version_id != dataset.current_version_id,
        "can_roll_back": repair.status == "approved" and repair.result_version_id == dataset.current_version_id,
        "created_at": repair.created_at, "decided_at": repair.decided_at,
        "rolled_back_at": repair.rolled_back_at,
        "summary": {k: repair.preview.get(k) for k in ("changed_cells", "removed_rows", "removed_columns",
                                                       "quality_before", "quality_after")},
    }
    if with_preview:
        view["preview"] = repair.preview
    return view


def model_view(model: RiskModel) -> dict:
    return {"id": model.id, "name": model.name, "dataset_id": model.dataset_id, "dataset_name": model.dataset_name,
            "is_synthetic": model.is_synthetic, "config": model.config, "evaluation": model.evaluation,
            "duration_ms": model.duration_ms, "created_at": model.created_at}


def graph_view(graph: PipelineGraph) -> dict:
    return {"id": graph.id, "name": graph.name, "nodes": graph.nodes, "edges": graph.edges,
            "history": graph.history or None, "updated_at": graph.updated_at}


def audit_view(entry: AuditLog) -> dict:
    return {"id": entry.id, "action": entry.action, "message": entry.message,
            "dataset_id": entry.dataset_id, "dataset_name": entry.dataset_name, "detail": entry.detail,
            "created_at": entry.created_at}
