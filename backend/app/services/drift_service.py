"""Distribution drift between a reference sample and a current sample."""
import numpy as np
import pandas as pd
from scipy import stats

from app.core.errors import InvalidInput
from app.utils.column_types import infer_type, numeric_columns, order_key
from app.utils.values import as_float, number, written

ALPHA = 0.05
PSI_MODERATE, PSI_HIGH = 0.10, 0.25  # customary rules of thumb, not statistical thresholds
PSI_BINS = 10
EPSILON = 1e-4  # floor for empty bins, which would otherwise make PSI infinite
MAX_CATEGORIES = 20
MIN_SAMPLE = 30


def population_stability_index(reference: np.ndarray, current: np.ndarray) -> float:
    """PSI = sum((c - r) * ln(c / r)) over bin proportions, with empty bins floored at EPSILON."""
    r = np.maximum(np.asarray(reference, float) / np.sum(reference), EPSILON)
    c = np.maximum(np.asarray(current, float) / np.sum(current), EPSILON)
    return float(np.sum((c - r) * np.log(c / r)))


def split_by_time(frame: pd.DataFrame, column: str, cutoff: str | None) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Split one dataset into the rows before a cutoff and the rows from it onwards."""
    if column not in frame.columns:
        raise InvalidInput(f"Unknown time column '{column}'.")
    try:
        key = order_key(frame[column])
    except ValueError as exc:
        raise InvalidInput(f"'{column}' cannot be used as a time column: {exc}.") from exc
    usable = key.notna()
    if usable.sum() < 2 or key.nunique() < 2:
        raise InvalidInput(f"'{column}' has no two distinct, unambiguous dates to split on.")
    if cutoff:
        point = order_key(pd.Series([cutoff], dtype="str")).iloc[0]
        if column in numeric_columns(frame):
            try:
                point = float(cutoff)
            except ValueError:
                point = float("nan")
        if np.isnan(point):
            raise InvalidInput("The cutoff must be a date such as 2024-06-30, or a number for a numeric column.")
    else:
        point = float(key[usable].median())
        if point == key[usable].min():
            point = float(key[usable & (key > point)].min())
    before, after = frame[usable & (key < point)], frame[usable & (key >= point)]
    if before.empty or after.empty:
        raise InvalidInput("The cutoff leaves one of the two periods empty.")
    shown = cutoff or (number(point) if column in numeric_columns(frame)
                       else pd.Timestamp(point, unit="s").isoformat())
    return before, after, {"column": column, "cutoff": shown, "excluded_rows": int((~usable).sum())}


def detect_drift(reference: pd.DataFrame, current: pd.DataFrame, columns: list[str] | None = None) -> dict:
    shared = [c for c in reference.columns if c in current.columns]
    if columns is not None:
        missing = [c for c in columns if c not in shared]
        if missing:
            raise InvalidInput(f"Not present in both samples: {', '.join(missing)}.")
        shared = [c for c in shared if c in columns]
    if not shared:
        raise InvalidInput("The two samples have no columns in common.")
    features, skipped = [], []
    for name in shared:
        result, reason = _compare(reference[name], current[name])
        if result:
            features.append(result)
        else:
            skipped.append({"column": name, "reason": reason})

    if features:
        # Many tests raise the odds of a chance finding: control the false discovery rate.
        adjusted = stats.false_discovery_control([f["p_value"] for f in features], method="bh")
        for feature, p in zip(features, adjusted):
            feature["p_adjusted"] = float(p)
            feature["significant"] = bool(p < ALPHA)
            feature["severity"] = _severity(feature)
            feature["explanation"] = _explain(feature)
    rank = {"high": 0, "moderate": 1, "low": 2, "none": 3}
    features.sort(key=lambda f: (rank[f["severity"]], -f["psi"]))
    warnings = []
    if min(len(reference), len(current)) < MIN_SAMPLE:
        warnings.append(f"One sample has fewer than {MIN_SAMPLE} rows. PSI and test results are unreliable "
                        "at this size.")
    return {
        "reference_rows": len(reference),
        "current_rows": len(current),
        "features": features,
        "skipped": skipped,
        "schema_changes": {
            "only_in_reference": [c for c in reference.columns if c not in current.columns],
            "only_in_current": [c for c in current.columns if c not in reference.columns],
        },
        "severity_counts": {level: sum(f["severity"] == level for f in features) for level in rank},
        "drifted": sum(f["severity"] in ("moderate", "high") for f in features),
        "warnings": warnings,
        "method": f"PSI over {PSI_BINS} reference-quantile bins (numeric) or category shares. Two-sample "
                  "Kolmogorov-Smirnov test for numeric columns, chi-square test for categorical ones, "
                  "p-values adjusted with Benjamini-Hochberg. "
                  f"Severity: high at PSI ≥ {PSI_HIGH}, moderate at PSI ≥ {PSI_MODERATE:.2f}, low when only the test "
                  f"is significant (adjusted p < {ALPHA}).",
        "note": "Drift means the data looks different from the reference. It can reflect a real change in the "
                "world and is not by itself a data error.",
    }


def _compare(reference: pd.Series, current: pd.Series) -> tuple[dict | None, str]:
    if reference.notna().sum() == 0 or current.notna().sum() == 0:
        return None, "no values in one of the samples"
    numeric = [s.name in numeric_columns(s.to_frame()) for s in (reference, current)]
    types = [infer_type(s).semantic for s in (reference, current)]
    if "identifier" in types:
        return None, "identifier column"
    if numeric[0] != numeric[1]:
        return None, f"numeric in one sample only ({reference.dtype} and {current.dtype})"
    if all(numeric):
        result = _numeric(as_float(reference), as_float(current))
    else:
        if "datetime" in types:
            return None, "date column"
        levels = max(reference.nunique(), current.nunique())
        if "text" in types and levels > MAX_CATEGORIES:
            return None, f"free text with {levels:,} distinct values"
        result = _categorical(reference, current)
    if result is None:
        return None, "a single identical value in both samples"
    result["column"] = reference.name
    result["missing_pct"] = {"reference": number(100 * reference.isna().mean()),
                             "current": number(100 * current.isna().mean())}
    return result, ""


def _numeric(reference: np.ndarray, current: np.ndarray) -> dict | None:
    r, c = reference[~np.isnan(reference)], current[~np.isnan(current)]
    if not len(r) or not len(c) or (np.ptp(r) == 0 and np.ptp(c) == 0 and r[0] == c[0]):
        return None
    distinct = np.unique(np.concatenate([r, c]))
    if len(distinct) <= PSI_BINS:  # few levels: one bin per value
        edges = np.concatenate([[-np.inf], (distinct[:-1] + distinct[1:]) / 2, [np.inf]])
    else:
        inner = np.unique(np.quantile(r, np.linspace(0, 1, PSI_BINS + 1)[1:-1]))
        edges = np.concatenate([[-np.inf], inner, [np.inf]])
    psi = population_stability_index(np.histogram(r, edges)[0], np.histogram(c, edges)[0])
    test = stats.ks_2samp(r, c)
    shown = np.histogram_bin_edges(np.concatenate([r, c]), bins=min(16, max(4, len(distinct))))
    ref_share, cur_share = np.histogram(r, shown)[0] / len(r), np.histogram(c, shown)[0] / len(c)

    def summary(v: np.ndarray) -> dict:
        return {"count": len(v), "mean": number(v.mean()), "median": number(np.median(v)),
                "std": number(v.std(ddof=1)) if len(v) > 1 else None,
                "min": number(v.min()), "max": number(v.max())}

    return {
        "kind": "numeric", "psi": round(psi, 4), "test": "Kolmogorov-Smirnov",
        "statistic": number(test.statistic), "p_value": float(test.pvalue),
        "reference": summary(r), "current": summary(c),
        "distribution": [{"label": f"{a:.4g} – {b:.4g}", "reference": number(100 * x, 4), "current": number(100 * y, 4)}
                         for a, b, x, y in zip(shown[:-1], shown[1:], ref_share, cur_share)],
    }


def _categorical(reference: pd.Series, current: pd.Series) -> dict | None:
    r, c = reference.dropna().astype(str).value_counts(), current.dropna().astype(str).value_counts()
    combined = r.add(c, fill_value=0).sort_values(ascending=False, kind="stable")
    if len(combined) < 2:
        return None
    kept = list(combined.index[:MAX_CATEGORIES])
    table = [[int(r.get(k, 0)), int(c.get(k, 0))] for k in kept]
    labels = list(kept)
    if len(combined) > len(kept):
        table.append([int(r.sum()) - sum(t[0] for t in table), int(c.sum()) - sum(t[1] for t in table)])
        labels.append("(all other values)")
    counts = np.array(table).T
    test = stats.chi2_contingency(counts, correction=False)
    result = {
        "kind": "categorical", "psi": round(population_stability_index(counts[0], counts[1]), 4),
        "test": "Chi-square", "statistic": number(test.statistic), "p_value": float(test.pvalue),
        "degrees_of_freedom": int(test.dof),
        "reference": {"count": int(r.sum()), "distinct": len(r)},
        "current": {"count": int(c.sum()), "distinct": len(c)},
        "new_categories": [str(v) for v in c.index if v not in r.index][:10],
        "lost_categories": [str(v) for v in r.index if v not in c.index][:10],
        "distribution": [{"label": label, "reference": number(100 * a / r.sum(), 4), "current": number(100 * b / c.sum(), 4)}
                         for label, (a, b) in zip(labels, table)],
    }
    if (test.expected_freq < 5).mean() > 0.2:
        result["caution"] = "More than 20% of expected counts are below 5, so the chi-square p-value is approximate."
    return result


def _severity(feature: dict) -> str:
    if feature["psi"] >= PSI_HIGH:
        return "high"
    if feature["psi"] >= PSI_MODERATE:
        return "moderate"
    return "low" if feature["significant"] else "none"


def _explain(feature: dict) -> str:
    name, r, c = feature["column"], feature["reference"], feature["current"]
    if feature["kind"] == "numeric":
        change = (f"mean moved from {written(r['mean'], 4)} to {written(c['mean'], 4)} "
                  f"and median from {written(r['median'], 4)} to {written(c['median'], 4)}")
    else:
        top = max(feature["distribution"], key=lambda d: abs(d["current"] - d["reference"]))
        change = f"the largest shift is '{top['label']}', from {top['reference']:.1f}% to {top['current']:.1f}% of rows"
        if feature["new_categories"]:
            change += f"; new values: {', '.join(feature['new_categories'][:3])}"
    if feature["severity"] == "none":
        return f"No meaningful change in {name}: {change}."
    evidence = ("The test supports a real difference" if feature["significant"]
                else "The test does not confirm the difference, which may be sampling noise")
    p = feature["p_adjusted"]
    return f"In {name}, {change}. {evidence} (adjusted p {'< 0.001' if p < 0.001 else f'= {p:.3f}'})."
