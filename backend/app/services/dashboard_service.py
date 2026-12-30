"""Overview figures, all derived from stored results of the versions that are current now."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import AnalysisRun, AuditLog, Dataset, DatasetVersion, Repair, User
from app.schemas.views import audit_view, dataset_view
from app.services import analysis_service
from app.services.pipeline_graph_service import scoring_runs

ISSUE_KINDS = ("missing_values", "duplicates", "type_mismatch", "inconsistent_format", "inconsistent_categories",
               "rule_violation")


def overview(db: Session, user: User) -> dict:
    datasets = list(db.scalars(select(Dataset).where(Dataset.owner_id == user.id).order_by(Dataset.id.desc())))
    per_dataset, issues, drift, recent = [], [], [], []
    history_of = analysis_service.version_history(db, user)
    for dataset in datasets:
        runs = {kind: analysis_service.latest(db, dataset, kind)
                for kind in ("profile", "quality", "anomaly", "diagnostics", "drift")}
        version = db.get(DatasetVersion, dataset.current_version_id)
        score = runs["quality"].result["score"] if runs["quality"] else None
        recent.append(dataset_view(dataset, version, score))
        if runs["drift"]:
            result = runs["drift"].result
            drift.append({"run_id": runs["drift"].id, "dataset_id": dataset.id, "dataset": dataset.name,
                          "reference": runs["drift"].params["reference_name"], **result["severity_counts"]})
        if not (runs["profile"] and runs["quality"] and runs["anomaly"]):
            continue
        profile, anomaly = runs["profile"].result, runs["anomaly"].result
        per_dataset.append({
            "id": dataset.id, "name": dataset.name, "rows": profile["rows"], "is_synthetic": dataset.is_synthetic,
            "score": score, "history": history_of.get(dataset.id, []),
            "dimensions": {d["name"]: d["score"] for d in runs["quality"].result["dimensions"]},
            "missing_cells": profile["missing_cells"], "missing_pct": profile["missing_pct"],
            "duplicate_rows": profile["duplicate_rows"],
            "iqr_rows": anomaly["iqr"]["flagged_rows"], "forest_rows": anomaly["isolation_forest"]["flagged_rows"],
            "anomalous_rows": anomaly["comparison"]["either"] if anomaly["comparison"] else anomaly["iqr"]["flagged_rows"],
            "missing_columns": sorted(({"column": c["name"], "missing": c["missing"], "pct": c["missing_pct"]}
                                       for c in profile["column_profiles"] if c["missing"]),
                                      key=lambda c: -c["pct"])[:12],
            "column_scores": sorted(({"column": c["column"], "score": c["score"]}
                                     for c in runs["quality"].result["columns"]), key=lambda c: c["score"])[:12],
        })
        if runs["diagnostics"]:
            issues += [{"dataset_id": dataset.id, "dataset": dataset.name, **{k: f[k] for k in (
                "id", "title", "severity", "affected", "description")}}
                for f in runs["diagnostics"].result["findings"] if f["kind"] in ISSUE_KINDS]
    severity = {"high": 0, "medium": 1, "low": 2, "info": 3}
    issues.sort(key=lambda i: (severity[i["severity"]], -i["affected"]))

    risk = {}
    for entry in scoring_runs(db, user):
        risk.setdefault(entry.dataset_id, entry)
    names = {d.id: d.name for d in datasets}
    risk_views = [{"dataset_id": r.dataset_id, "dataset": names[r.dataset_id], "model": r.params["model_name"], "runs": r.result["runs"],
                   "elevated": r.result["elevated"], "threshold": r.result["threshold"],
                   "is_synthetic": r.result["is_synthetic"], "distribution": r.result["distribution"],
                   "groups": r.result["groups"][:10], "group_column": r.result["group_column"]}
                  for r in risk.values() if r.dataset_id in names]

    history = db.execute(select(AnalysisRun.dataset_id, AnalysisRun.result, AnalysisRun.created_at, DatasetVersion.number)
                         .join(DatasetVersion, DatasetVersion.id == AnalysisRun.version_id)
                         .where(AnalysisRun.owner_id == user.id, AnalysisRun.kind == "quality")
                         .order_by(AnalysisRun.id.desc()).limit(200)).all()
    repairs = db.execute(select(Repair, Dataset.name).join(Dataset, Dataset.id == Repair.dataset_id)
                         .where(Repair.owner_id == user.id, Repair.status == "approved")
                         .order_by(Repair.decided_at.desc()).limit(6)).all()
    activity = db.scalars(select(AuditLog).where(AuditLog.owner_id == user.id, AuditLog.dataset_id.is_not(None))
                          .order_by(AuditLog.id.desc()).limit(10))
    return {
        "totals": {
            "datasets": len(per_dataset),
            "average_score": round(sum(d["score"] for d in per_dataset) / len(per_dataset), 1) if per_dataset else None,
            "missing_cells": sum(d["missing_cells"] for d in per_dataset) if per_dataset else None,
            "duplicate_rows": sum(d["duplicate_rows"] for d in per_dataset) if per_dataset else None,
            "anomalous_rows": sum(d["anomalous_rows"] for d in per_dataset) if per_dataset else None,
            "pipeline_risks": sum(r["elevated"] for r in risk_views) if risk_views else None,
        },
        "datasets": per_dataset,
        "quality_trend": [{"dataset_id": dataset_id, "dataset": names[dataset_id], "score": result["score"],
                           "version": number, "created_at": created}
                          for dataset_id, result, created, number in reversed(history) if dataset_id in names],
        "drift": drift, "risk": risk_views,
        "recent_datasets": recent[:5], "issues": issues[:8], "issue_total": len(issues),
        "approved_repairs": [{"id": r.id, "title": r.title, "dataset": name, "dataset_id": r.dataset_id,
                              "decided_at": r.decided_at} for r, name in repairs],
        "activity": [audit_view(a) for a in activity],
    }
