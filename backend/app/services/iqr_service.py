"""Univariate outlier screening with the interquartile range rule."""
import numpy as np
import pandas as pd

from app.core.errors import InvalidInput
from app.utils.column_types import numeric_columns, quantity_columns
from app.utils.values import as_float, number, records, written

DEFAULT_K = 1.5
MIN_VALUES = 4
MAX_RECORDS = 200
MAX_PLOTTED_OUTLIERS = 80


def resolve_columns(frame: pd.DataFrame, requested: list[str] | None) -> list[str]:
    if requested is None:
        return quantity_columns(frame)
    available = set(numeric_columns(frame))
    unusable = [c for c in requested if c not in available]
    if unusable:
        raise InvalidInput(f"Not numeric or not in this dataset: {', '.join(unusable)}.")
    return list(dict.fromkeys(requested))


def detect_outliers(frame: pd.DataFrame, k: float = DEFAULT_K,
                    columns: list[str] | None = None) -> tuple[dict, np.ndarray]:
    """Return the JSON-ready result and a boolean mask of flagged rows."""
    if not (np.isfinite(k) and k > 0):
        raise InvalidInput("The multiplier k must be greater than 0.")
    names = resolve_columns(frame, columns)
    flagged = np.zeros(len(frame), dtype=bool)
    reasons: dict[int, list[dict]] = {}
    summaries, skipped = [], []
    for name in names:
        values = as_float(frame[name])
        present = values[~np.isnan(values)]
        if len(present) < MIN_VALUES:
            skipped.append({"column": name, "reason": f"fewer than {MIN_VALUES} values"})
            continue
        q1, median, q3 = np.percentile(present, [25, 50, 75])
        iqr = q3 - q1
        if iqr == 0:
            skipped.append({"column": name, "reason": "IQR is 0 (at least half of the values are equal), "
                                                      "so the rule would flag every other value"})
            continue
        lower, upper = q1 - k * iqr, q3 + k * iqr
        with np.errstate(invalid="ignore"):
            below, above = values < lower, values > upper
        outside = below | above
        inside = present[(present >= lower) & (present <= upper)]
        flagged |= outside
        rows = np.flatnonzero(outside)
        for row in rows:
            value = values[row]
            bound, side = (lower, "below the lower") if below[row] else (upper, "above the upper")
            reasons.setdefault(int(row), []).append({
                "column": name, "value": number(value, 8), "lower": number(lower), "upper": number(upper),
                "reason": f"{name} = {written(value)} is {side} bound {written(bound)} "
                          f"({abs(value - bound) / iqr:.1f} × IQR beyond it)",
            })
        outliers = np.sort(values[outside])
        if len(outliers) > MAX_PLOTTED_OUTLIERS:  # keep the extremes and an even spread between
            outliers = outliers[np.linspace(0, len(outliers) - 1, MAX_PLOTTED_OUTLIERS).astype(int)]
        summaries.append({
            "column": name, "count": len(present),
            "q1": number(q1), "median": number(median), "q3": number(q3), "iqr": number(iqr),
            "lower": number(lower), "upper": number(upper),
            "min": number(present.min()), "max": number(present.max()),
            "whisker_low": number(inside.min()), "whisker_high": number(inside.max()),
            "outliers": len(rows), "below": int(below.sum()), "above": int(above.sum()),
            "outlier_pct": number(100 * len(rows) / len(present)),
            "outlier_values": [number(v) for v in outliers],
        })
    # Rows breaking the most bounds first, then in file order.
    shown = sorted(reasons, key=lambda r: (-len(reasons[r]), r))[:MAX_RECORDS]
    return {
        "k": k,
        "columns": summaries,
        "skipped": skipped,
        "flagged_rows": int(flagged.sum()),
        "flagged_values": sum(s["outliers"] for s in summaries),
        "records": [{**record, "_reasons": reasons[i]}
                    for i, record in zip(shown, records(frame.iloc[shown]))],
        "records_shown": len(shown),
        "note": "Statistical outliers are unusual values, not confirmed errors. Review them before acting.",
    }, flagged
