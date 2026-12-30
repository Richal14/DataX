"""Measure DataX on the synthetic samples and write docs/evaluation-results.json.

Run from the backend folder:  python -m scripts.evaluate
Every number quoted in docs/EVALUATION.md comes from this script.
"""
import json
import os
import platform
import statistics
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, precision_recall_fscore_support, roc_auc_score

from app.services.diagnostics_service import diagnose
from app.services.drift_service import detect_drift
from app.services.ingestion_service import read_file
from app.services.iqr_service import detect_outliers
from app.services.isolation_forest_service import compare_methods, detect_anomalies
from app.services.pipeline_risk_service import score_runs, train
from app.services.profiling_service import profile_dataset
from app.services.quality_service import DEFAULT_WEIGHTS, assess_quality
from app.services.repair_service import apply_repair, build_preview, changed_cells
from app.utils.column_types import category_variants, infer_type

BACKEND = Path(__file__).resolve().parent.parent
SAMPLES = BACKEND / "sample_data"
OUT = BACKEND.parent / "docs" / "evaluation-results.json"
FEATURES = ["pipeline_name", "input_rows", "upstream_delay_min", "retry_count", "memory_pct", "schema_changed"]


def load(name: str) -> pd.DataFrame:
    return read_file(SAMPLES / name, Path(name).suffix[1:])[0]


def detection(actual: np.ndarray, flagged: np.ndarray) -> dict:
    precision, recall, f1, _ = precision_recall_fscore_support(actual, flagged, average="binary", zero_division=0)
    return {"flagged": int(flagged.sum()), "true_positives": int((flagged & actual).sum()),
            "precision": round(float(precision), 3), "recall": round(float(recall), 3), "f1": round(float(f1), 3)}


def profiling(truth: dict) -> list[dict]:
    frame = load("synthetic_customers.csv")
    profile, unique = profile_dataset(frame), frame.drop_duplicates()
    expected = truth["customers"]
    found = {
        "rows": profile["rows"], "missing_total": profile["missing_cells"], "duplicate_rows": profile["duplicate_rows"],
        "non_numeric_ages": infer_type(unique["age"]).invalid_count,
        "country_variants": int(unique["country"].isin(category_variants(unique["country"])).sum()),
    }
    return [{"defect": k, "injected": expected[k], "found": int(v)} for k, v in found.items()]


def anomalies(truth: dict) -> dict:
    frame = load("synthetic_sensors.parquet")
    actual = np.zeros(len(frame), dtype=bool)
    actual[np.array(truth["sensors"]["anomalous_rows"]) - 1] = True
    _, iqr = detect_outliers(frame)
    _, forest, scores = detect_anomalies(frame)
    seeds = [detection(actual, detect_anomalies(frame, random_state=s)[1])["f1"] for s in range(5)]
    return {
        "rows": len(frame), "injected": int(actual.sum()),
        "iqr_k_1.5": detection(actual, iqr),
        "isolation_forest_0.05": {
            **detection(actual, forest),
            "roc_auc": round(roc_auc_score(actual, scores), 3), "pr_auc": round(average_precision_score(actual, scores), 3)},
        "forest_f1_over_5_seeds": {"min": min(seeds), "max": max(seeds)},
        "forest_by_contamination": {str(c): detection(actual, detect_anomalies(frame, contamination=c)[1])
                                    for c in (0.02, 0.04, 0.1)},
        "flagged_by_both": detection(actual, iqr & forest), "flagged_by_either": detection(actual, iqr | forest),
        "overlap": {k: int(v) for k, v in compare_methods(iqr, forest).items() if isinstance(v, (int, np.integer))},
    }


def drift(truth: dict) -> dict:
    reference, current = load("synthetic_orders_reference.json"), load("synthetic_orders_current.json")
    features = detect_drift(reference, current)["features"]
    # No real change: compare random halves of one sample and count how often a feature is reported anyway.
    checks = reported = moderate = 0
    for seed in range(40):
        shuffled = reference.sample(frac=1, random_state=seed)
        for f in detect_drift(shuffled.iloc[:450], shuffled.iloc[450:])["features"]:
            checks += 1
            reported += f["severity"] != "none"
            moderate += f["severity"] in ("moderate", "high")
    return {"injected": truth["orders"]["shifted"],
            "features": [{k: f[k] for k in ("column", "severity", "psi", "p_adjusted") if k in f} for f in features],
            "no_change_check": {"feature_comparisons": checks, "reported": reported, "moderate_or_high": moderate}}


def risk() -> dict:
    runs = load("synthetic_pipeline_runs.csv")
    artifact, result = train(runs, "status", "failed", FEATURES, time_column="started_at")
    keep = ("train_runs", "test_runs", "class_balance", "threshold", "precision", "recall", "f1", "accuracy",
            "roc_auc", "pr_auc", "confusion", "baseline")
    seeds = [train(runs, "status", "failed", FEATURES, time_column="started_at", random_state=s)[1] for s in (0, 1, 2)]
    # Labels were drawn at random from this rule, so even the rule itself cannot rank the test runs perfectly.
    test = runs.sort_values("started_at", kind="stable").iloc[-result["test_runs"]:]
    schema = test["schema_changed"].astype(str).str.lower().eq("true").astype(float)
    logit = (0.045 * test["upstream_delay_min"].astype(float) + 0.9 * test["retry_count"].astype(float)
             + 0.045 * test["memory_pct"].astype(float) + 2.2 * schema
             + 0.9 * np.log(test["input_rows"].astype(float)) + 0.8 * test["pipeline_name"].eq("feature_build"))
    config = {k: artifact["config"][k] for k in ("n_estimators", "max_depth", "min_samples_leaf", "balance_classes",
                                                 "threshold", "test_fraction", "random_state")}
    return {"config": config, **{k: result[k] for k in keep},
            "ceiling_roc_auc": round(roc_auc_score(test["status"].eq("failed"), logit), 3),
            "other_seeds": [{k: round(s[k], 3) for k in ("precision", "recall", "f1", "roc_auc")} for s in seeds]}


def repairs() -> dict:
    original = load("synthetic_customers.csv")
    frame, steps = original.copy(), []
    before_hash = pd.util.hash_pandas_object(original.astype(str)).sum()
    while True:
        done = {(s["action"], s["column"]) for s in steps}
        options = [(f, f["repairs"][0]) for f in diagnose(frame)["findings"] if f["repairs"]]
        options = [(f, r) for f, r in options if (r["action"], r["params"].get("column")) not in done]
        if not options:
            break
        _, repair = options[0]
        after = apply_repair(frame, repair["action"], repair["params"])
        preview = build_preview(frame, after, DEFAULT_WEIGHTS, {})
        column = repair["params"].get("column")
        kept = frame.loc[after.index]
        others = sum(int(changed_cells(kept[c], after[c]).sum()) for c in after.columns if c != column)
        steps.append({"action": repair["action"], "column": column, "cells_changed": preview["changed_cells"],
                      "rows_removed": preview["removed_rows"], "other_cells_changed": others,
                      "quality_before": preview["quality_before"], "quality_after": preview["quality_after"]})
        frame = after.reset_index(drop=True)
    # How far off are filled values? Hide known readings, fill them, compare.
    known = original["monthly_spend"].astype(float).dropna().reset_index(drop=True)
    errors = {"median": [], "mean": []}
    for seed in range(20):
        hidden = np.random.default_rng(seed).choice(len(known), len(known) // 10, replace=False)
        holed = pd.DataFrame({"x": known.copy()})
        holed.loc[hidden, "x"] = np.nan
        filled = apply_repair(holed, "impute_median", {"column": "x"})["x"].astype(float)
        errors["median"].append(float((filled[hidden] - known[hidden]).abs().mean()))
        errors["mean"].append(float((holed["x"].mean() - known[hidden]).abs().mean()))
    return {
        "steps": steps, "original_unchanged": bool(before_hash == pd.util.hash_pandas_object(original.astype(str)).sum()),
        "quality_before": assess_quality(original)["score"], "quality_after": assess_quality(frame)["score"],
        "missing_after": int(frame.isna().sum().sum()), "duplicates_after": int(frame.duplicated().sum()),
        "rows_after": len(frame),
        "imputation": {"column": "monthly_spend", "column_std": round(float(known.std()), 2),
                       "median_fill_mae": round(statistics.mean(errors["median"]), 2),
                       "mean_fill_mae": round(statistics.mean(errors["mean"]), 2)},
    }


def timed(call):
    start = time.perf_counter()
    result = call()
    return result, round(time.perf_counter() - start, 2)


def timing(folder: Path) -> list[dict]:
    rows = []
    for n in (1_000, 10_000, 100_000):
        rng = np.random.default_rng(n)
        frame = pd.DataFrame({
            "id": np.arange(n), "a": rng.normal(50, 10, n).round(3), "b": rng.lognormal(3, 0.5, n).round(3),
            "c": rng.integers(0, 500, n), "d": rng.normal(0, 1, n).round(3),
            "city": rng.choice(["Oslo", "oslo", "Lima", "Pune"], n), "kind": rng.choice(["x", "y", "z"], n),
            "day": pd.Timestamp("2024-01-01") + pd.to_timedelta(rng.integers(0, 365, n), unit="D"),
            "flag": rng.random(n) < 0.5, "note": [f"text {i % 997}" for i in range(n)]})
        frame.loc[rng.random(n) < 0.05, "a"] = np.nan
        path = folder / f"datax-timing-{n}.csv"
        frame.to_csv(path, index=False)
        row = {"rows": n, "columns": frame.shape[1], "file_mb": round(path.stat().st_size / 1e6, 2)}
        try:
            (data, _), row["read"] = timed(lambda: read_file(path, "csv"))
        finally:
            path.unlink()
        _, row["profile"] = timed(lambda: profile_dataset(data))
        _, row["quality"] = timed(lambda: assess_quality(data))
        _, row["iqr"] = timed(lambda: detect_outliers(data))
        _, row["isolation_forest"] = timed(lambda: detect_anomalies(data))
        _, row["diagnostics"] = timed(lambda: diagnose(data))
        half = n // 2
        _, row["drift"] = timed(lambda: detect_drift(data.iloc[:half], data.iloc[half:]))
        rows.append(row)
    return rows


def main() -> None:
    truth = json.loads((SAMPLES / "ground_truth.json").read_text(encoding="utf-8"))
    # These parts are independent. Timing runs afterwards, alone, so that nothing distorts it.
    with ProcessPoolExecutor(max_workers=3) as pool:
        jobs = {"profiling": pool.submit(profiling, truth), "anomalies": pool.submit(anomalies, truth),
                "drift": pool.submit(drift, truth), "risk": pool.submit(risk), "repairs": pool.submit(repairs)}
        quality = {name: job.result() for name, job in jobs.items()}
    runs = load("synthetic_pipeline_runs.csv")
    (artifact, _), train_seconds = timed(lambda: train(runs, "status", "failed", FEATURES, time_column="started_at"))
    _, score_seconds = timed(lambda: score_runs(artifact, runs))
    with tempfile.TemporaryDirectory() as folder:
        seconds = timing(Path(folder))
    results = {
        "data": "synthetic",
        "environment": {"python": platform.python_version(), "system": f"{platform.system()} {platform.release()}",
                        "logical_cpus": os.cpu_count(),
                        **{p: version(p) for p in ("pandas", "numpy", "scipy", "scikit-learn")}},
        **quality,
        "timing_seconds": {"analysis": seconds, "risk_training_2000_runs": train_seconds,
                           "risk_scoring_2000_runs": score_seconds},
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(results, indent=2, default=float) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=1, default=float))


if __name__ == "__main__":
    main()
