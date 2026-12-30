"""Runs analyses, stores their results and answers which result is current."""
import logging
import threading
import time
from datetime import datetime

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import SessionLocal
from app.models.entities import AnalysisRun, Dataset, DatasetVersion, User
from app.services import dataset_service
from app.services.diagnostics_service import diagnose
from app.services.iqr_service import DEFAULT_K, detect_outliers
from app.services.isolation_forest_service import DEFAULTS, compare_methods, detect_anomalies
from app.services.profiling_service import profile_dataset
from app.services.quality_service import DEFAULT_WEIGHTS, assess_quality
from app.utils.column_types import forget_values

log = logging.getLogger("datax")
_slots = threading.BoundedSemaphore(get_settings().analyses_at_once)


def preferences(user: User) -> dict:
    return {"weights": DEFAULT_WEIGHTS, "iqr_k": DEFAULT_K, **DEFAULTS, **(user.preferences or {})}


def run_anomalies(frame: pd.DataFrame, params: dict) -> dict:
    iqr, iqr_mask = detect_outliers(frame, params["k"], params.get("iqr_columns"))
    forest, forest_mask, _ = detect_anomalies(frame, params.get("forest_columns"), params["contamination"],
                                              params["n_estimators"], params["random_state"])
    return {"iqr": iqr, "isolation_forest": forest,
            "comparison": compare_methods(iqr_mask, forest_mask) if forest["available"] else None}


def default_params(kind: str, dataset: Dataset, user: User) -> dict:
    prefs = preferences(user)
    return {
        "profile": {},
        "quality": {"weights": prefs["weights"], "rules": dataset.rules or {}},
        "anomaly": {"k": prefs["iqr_k"], "contamination": prefs["contamination"],
                    "n_estimators": prefs["n_estimators"], "random_state": prefs["random_state"]},
        "diagnostics": {"rules": dataset.rules or {}, "k": prefs["iqr_k"]},
    }[kind]


RUNNERS = {
    "profile": lambda frame, p: profile_dataset(frame),
    "quality": lambda frame, p: assess_quality(frame, p["weights"], p["rules"]),
    "anomaly": run_anomalies,
    "diagnostics": lambda frame, p: diagnose(frame, p["rules"], p["k"]),
}


def run(db: Session, user: User, dataset: Dataset, kind: str, params: dict | None = None,
        frame: pd.DataFrame | None = None) -> AnalysisRun:
    """Run one analysis on the dataset's current version. The caller commits."""
    version_id = dataset.current_version_id
    if frame is None:
        frame = dataset_service.load_frame(db, dataset, version_id)
    params = params or default_params(kind, dataset, user)
    started = time.perf_counter()
    result = RUNNERS[kind](frame, params)
    return store(db, user, dataset, version_id, kind, params, result, started)


def store(db: Session, user: User, dataset: Dataset, version_id: int, kind: str, params: dict,
          result: dict, started: float) -> AnalysisRun:
    entry = AnalysisRun(owner_id=user.id, dataset_id=dataset.id, version_id=version_id, kind=kind, params=params,
                        result=result, duration_ms=round(1000 * (time.perf_counter() - started)))
    db.add(entry)
    db.flush()
    return entry


def latest(db: Session, dataset: Dataset, kind: str) -> AnalysisRun | None:
    """Newest result for the version that is current now; results of other versions never leak in."""
    return db.scalars(select(AnalysisRun).where(
        AnalysisRun.dataset_id == dataset.id, AnalysisRun.kind == kind,
        AnalysisRun.version_id == dataset.current_version_id,
    ).order_by(AnalysisRun.id.desc()).limit(1)).first()


def last_analysed(db: Session, dataset: Dataset) -> datetime | None:
    """When the current version was last analysed, by the standard analysis or on request."""
    return db.scalar(select(func.max(AnalysisRun.created_at)).where(
        AnalysisRun.dataset_id == dataset.id, AnalysisRun.version_id == dataset.current_version_id,
        AnalysisRun.kind.in_(list(RUNNERS))))


def version_history(db: Session, user: User) -> dict[int, list[dict]]:
    """Counts of each analysed version, oldest first, by dataset. Only stored results, so gaps stay gaps."""
    wanted = {"missing_cells": ("profile", ("missing_cells",)), "duplicate_rows": ("profile", ("duplicate_rows",)),
              "anomalous_rows": ("anomaly", ("comparison", "either")), "iqr_rows": ("anomaly", ("iqr", "flagged_rows"))}
    points: dict[int, dict[int, dict]] = {}
    for name, (kind, path) in wanted.items():
        rows = db.execute(select(AnalysisRun.dataset_id, DatasetVersion.number, AnalysisRun.result[path].as_integer())
                          .join(DatasetVersion, DatasetVersion.id == AnalysisRun.version_id)
                          .where(AnalysisRun.owner_id == user.id, AnalysisRun.kind == kind).order_by(AnalysisRun.id))
        for dataset_id, number, value in rows:
            points.setdefault(dataset_id, {}).setdefault(number, {"version": number})[name] = value
    for versions in points.values():
        for point in versions.values():
            iqr = point.pop("iqr_rows", None)
            if point.get("anomalous_rows") is None:  # the model did not run, so only the IQR rule counts
                point["anomalous_rows"] = iqr
    return {dataset_id: [versions[n] for n in sorted(versions)] for dataset_id, versions in points.items()}


def latest_or_run(db: Session, user: User, dataset: Dataset, kind: str) -> AnalysisRun:
    entry = latest(db, dataset, kind)
    if entry is None:
        entry = run(db, user, dataset, kind)
        db.commit()
    return entry


def analyse_in_background(dataset_id: int, user_id: int) -> None:
    """Full standard analysis after an upload, repair or rollback. Uses its own session."""
    with _slots, SessionLocal() as db:
        dataset, user = db.get(Dataset, dataset_id), db.get(User, user_id)
        if dataset is None or user is None:
            return
        try:
            frame = dataset_service.load_frame(db, dataset)
            for kind in RUNNERS:
                run(db, user, dataset, kind, frame=frame)
            dataset.status, dataset.error = "ready", None
            db.commit()
        except Exception as exc:
            db.rollback()
            log.exception("Analysis of dataset %s failed", dataset_id)
            dataset = db.get(Dataset, dataset_id)
            if dataset is not None:
                dataset.status = "failed"
                dataset.error = f"The analysis stopped with an error ({type(exc).__name__}). The data itself is stored."
                db.commit()
        finally:
            forget_values()


def recover_interrupted() -> None:
    """Datasets left in 'processing' by a restart would otherwise wait forever."""
    with SessionLocal() as db:
        for dataset in db.scalars(select(Dataset).where(Dataset.status == "processing")):
            dataset.status, dataset.error = "failed", "The analysis was interrupted by a server restart."
        db.commit()
