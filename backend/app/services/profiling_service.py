"""Dataset profiling: structure, missingness, duplicates and descriptive statistics."""
import numpy as np
import pandas as pd

from app.utils.column_types import infer_type, is_text, numeric_columns
from app.utils.values import as_float, cell, number

TOP_VALUES = 10
HISTOGRAM_BINS = 20


def profile_dataset(frame: pd.DataFrame) -> dict:
    rows, columns = frame.shape
    missing = int(frame.isna().sum().sum())
    duplicates = int(frame.duplicated().sum())
    return {
        "rows": rows,
        "columns": columns,
        "cells": rows * columns,
        "missing_cells": missing,
        "missing_pct": number(100 * missing / (rows * columns)),
        "duplicate_rows": duplicates,
        "duplicate_pct": number(100 * duplicates / rows),
        "memory_bytes": int(frame.memory_usage(deep=True).sum()),
        "column_profiles": [profile_column(frame[name]) for name in frame.columns],
    }


def profile_column(series: pd.Series) -> dict:
    total = len(series)
    present = series.dropna()
    unique = int(present.nunique())
    kind = infer_type(series)
    counts = present.value_counts()
    profile = {
        "name": series.name,
        "stored_type": str(series.dtype),
        "inferred_type": kind.semantic,
        "expected_type": kind.expected,
        "value_kinds": kind.kinds,
        "type_mismatches": kind.invalid_count,
        "count": len(present),
        "missing": total - len(present),
        "missing_pct": number(100 * (total - len(present)) / total),
        "unique": unique,
        "unique_pct": number(100 * unique / len(present)) if len(present) else None,
        "top_values": [
            {"value": cell(value), "count": int(count), "pct": number(100 * count / len(present))}
            for value, count in counts.head(TOP_VALUES).items()
        ],
        "numeric": None,
        "text": None,
        "min": None,
        "max": None,
    }
    if present.empty:
        return profile
    if series.name in numeric_columns(series.to_frame()):
        profile["numeric"] = numeric_summary(series)
        profile["min"], profile["max"] = profile["numeric"]["min"], profile["numeric"]["max"]
    elif is_text(series):
        lengths = present.str.len()
        profile["text"] = {"min_length": int(lengths.min()), "max_length": int(lengths.max()),
                           "mean_length": number(lengths.mean())}
        profile["min"], profile["max"] = str(present.min()), str(present.max())
    else:
        profile["min"], profile["max"] = cell(present.min()), cell(present.max())
    return profile


def numeric_summary(series: pd.Series) -> dict | None:
    values = as_float(series)
    values = values[~np.isnan(values)]
    if not len(values):
        return None
    q1, median, q3 = np.percentile(values, [25, 50, 75])
    summary = {
        "min": number(values.min(), 12), "max": number(values.max(), 12),
        "mean": number(values.mean(), 8), "median": number(median, 8),
        # Sample standard deviation (n - 1), undefined for a single value.
        "std": number(values.std(ddof=1), 8) if len(values) > 1 else None,
        "q1": number(q1, 8), "q3": number(q3, 8),
        "zeros": int((values == 0).sum()), "negatives": int((values < 0).sum()),
        "skewness": None,
        "histogram": histogram(values),
    }
    if len(values) > 2 and values.std() > 0:
        summary["skewness"] = number(pd.Series(values).skew())
    return summary


def histogram(values: np.ndarray, bins: int = HISTOGRAM_BINS) -> list[dict]:
    if values.min() == values.max():
        return [{"from": number(values.min(), 8), "to": number(values.max(), 8), "count": len(values)}]
    counts, edges = np.histogram(values, bins=bins)
    return [{"from": number(a, 6), "to": number(b, 6), "count": int(c)}
            for a, b, c in zip(edges[:-1], edges[1:], counts)]
