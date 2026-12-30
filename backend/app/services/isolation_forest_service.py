"""Multivariate anomaly screening with Isolation Forest."""
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import IsolationForest
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from app.core.errors import InvalidInput
from app.services.iqr_service import MAX_RECORDS
from app.utils.column_types import infer_type, is_text, numeric_columns, quantity_columns
from app.utils.values import as_float, cell, number, records, written

MIN_ROWS = 20
MAX_ONE_HOT = 10
DEFAULTS = {"contamination": 0.05, "n_estimators": 200, "random_state": 42}


def encodable_columns(frame: pd.DataFrame) -> list[str]:
    return [c for c in frame.columns if infer_type(frame[c]).semantic in ("categorical", "boolean")]


def feature_matrix(frame: pd.DataFrame, numeric: list[str], encoded: list[str]) -> pd.DataFrame:
    """Plain float / object columns, the only two forms the scikit-learn transformers receive."""
    data = {c: as_float(frame[c]) for c in numeric}
    for c in encoded:
        data[c] = np.array([np.nan if pd.isna(v) else str(v) for v in frame[c]], dtype=object)
    return pd.DataFrame(data, index=frame.index)


def preprocessor(numeric: list[str], encoded: list[str], max_categories: int) -> ColumnTransformer:
    return ColumnTransformer([
        ("numeric", Pipeline([("impute", SimpleImputer(strategy="median")),
                              ("scale", StandardScaler())]), numeric),
        ("encoded", Pipeline([
            ("impute", SimpleImputer(strategy="constant", fill_value="(missing)")),
            ("one_hot", OneHotEncoder(handle_unknown="infrequent_if_exist", max_categories=max_categories,
                                      sparse_output=False)),
        ]), encoded),
    ])


def detect_anomalies(frame: pd.DataFrame, columns: list[str] | None = None,
                     contamination: float | str = DEFAULTS["contamination"],
                     n_estimators: int = DEFAULTS["n_estimators"],
                     random_state: int = DEFAULTS["random_state"]) -> tuple[dict, np.ndarray, np.ndarray]:
    """Return the JSON-ready result, a mask of flagged rows and the anomaly score of every row."""
    if contamination != "auto" and not 0 < float(contamination) <= 0.5:
        raise InvalidInput("Contamination must be 'auto' or a number above 0 and at most 0.5.")
    if not 10 <= n_estimators <= 1000:
        raise InvalidInput("The number of estimators must be between 10 and 1000.")

    empty = np.zeros(len(frame), dtype=bool)
    config = {"contamination": contamination, "n_estimators": n_estimators, "random_state": random_state}
    if columns is None:
        numeric, encoded = quantity_columns(frame), []
    else:
        numbers = set(numeric_columns(frame))
        categories = set(encodable_columns(frame))
        unusable = [c for c in columns if c not in numbers and c not in categories]
        if unusable:
            raise InvalidInput(f"Cannot be used as features: {', '.join(unusable)}. "
                               "Choose numeric or low-cardinality categorical columns.")
        numeric = [c for c in columns if c in numbers]
        encoded = [c for c in columns if c not in numbers]
    dropped = [c for c in (*numeric, *encoded) if frame[c].nunique() < 2]
    numeric = [c for c in numeric if c not in dropped]
    encoded = [c for c in encoded if c not in dropped]

    def unavailable(message: str) -> tuple[dict, np.ndarray, np.ndarray]:
        return ({"available": False, "message": message, "config": config, "flagged_rows": 0, "records": []},
                empty, np.full(len(frame), np.nan))

    if len(frame) < MIN_ROWS:
        return unavailable(f"Isolation Forest needs at least {MIN_ROWS} rows; this dataset has {len(frame)}.")
    if not numeric and not encoded:
        return unavailable("No usable features: the dataset has no measurement columns with varying values. "
                           "Convert numeric text in Data Repair, or choose categorical features.")

    features = feature_matrix(frame, numeric, encoded)
    model = Pipeline([
        ("prepare", preprocessor(numeric, encoded, MAX_ONE_HOT)),
        ("forest", IsolationForest(n_estimators=n_estimators, contamination=contamination,
                                   random_state=random_state)),
    ])
    flagged = model.fit_predict(features) == -1
    # scikit-learn returns the negated score; undo it so that higher means more anomalous.
    scores = -model.score_samples(features)
    threshold = float(-model.named_steps["forest"].offset_)

    order = [int(i) for i in np.argsort(-scores, kind="stable") if flagged[i]][:MAX_RECORDS]
    explain = _Explainer(frame, numeric, encoded)
    edges = np.histogram_bin_edges(scores, bins=24)
    normal_counts, _ = np.histogram(scores[~flagged], edges)
    flagged_counts, _ = np.histogram(scores[flagged], edges)
    return {
        "available": True,
        "config": config,
        "features": {"numeric": numeric, "encoded": encoded, "dropped_constant": dropped},
        "preprocessing": [
            "Numeric: missing values replaced by the column median, then standardised.",
            *([f"Categorical: missing kept as its own category, then one-hot encoded "
               f"(at most {MAX_ONE_HOT} levels, the rest grouped)."] if encoded else []),
        ],
        "imputed_cells": int(features[numeric].isna().sum().sum()) if numeric else 0,
        "threshold": number(threshold),
        "flagged_rows": int(flagged.sum()),
        "score_distribution": [
            {"from": number(a, 4), "to": number(b, 4), "normal": int(n), "anomaly": int(f)}
            for a, b, n, f in zip(edges[:-1], edges[1:], normal_counts, flagged_counts)],
        "records": [{**record, "_score": number(scores[i]), "_reasons": explain(i)}
                    for i, record in zip(order, records(frame.iloc[order]))],
        "records_shown": len(order),
        "note": "Contamination sets the share of rows flagged, so some rows are flagged even in clean data. "
                "Flagged rows are candidates for review, not confirmed errors. The listed features are those "
                "furthest from typical values, not an attribution computed by the model.",
    }, flagged, scores


class _Explainer:
    """Describes how far a flagged row sits from typical values, feature by feature."""

    def __init__(self, frame: pd.DataFrame, numeric: list[str], encoded: list[str]) -> None:
        self.values = {c: as_float(frame[c]) for c in numeric}
        self.centre, self.spread = {}, {}
        for c, values in self.values.items():
            q1, median, q3 = np.nanpercentile(values, [25, 50, 75])
            self.centre[c] = median
            # IQR / 1.349 estimates the standard deviation of normal data without outlier influence.
            self.spread[c] = (q3 - q1) / 1.349 or float(np.nanstd(values)) or 1.0
        self.frame = frame
        self.share = {c: frame[c].value_counts(normalize=True) for c in encoded}

    def __call__(self, row: int) -> list[dict]:
        found = []
        for c, values in self.values.items():
            if np.isnan(values[row]):
                continue
            deviation = (values[row] - self.centre[c]) / self.spread[c]
            if abs(deviation) >= 1.5:
                found.append((abs(deviation), {
                    "column": c, "value": number(values[row], 8), "typical": number(self.centre[c]),
                    "deviation": number(deviation, 3),
                    "reason": f"{c} = {written(values[row])} is {abs(deviation):.1f} robust standard deviations "
                              f"{'above' if deviation > 0 else 'below'} the median {written(self.centre[c])}"}))
        for c, share in self.share.items():
            value = self.frame[c].iloc[row]
            if pd.notna(value) and share[value] < 0.05:
                found.append((1 / share[value] / 20, {
                    "column": c, "value": cell(value),
                    "reason": f"{c} = {value} is rare ({share[value]:.1%} of rows)"}))
        found.sort(key=lambda item: -item[0])
        if not found:
            return [{"column": None, "reason": "No single feature is extreme; the combination of values is unusual."}]
        return [reason for _, reason in found[:4]]


def compare_methods(iqr_mask: np.ndarray, forest_mask: np.ndarray) -> dict:
    both = int((iqr_mask & forest_mask).sum())
    either = int((iqr_mask | forest_mask).sum())
    return {
        "both": both,
        "iqr_only": int((iqr_mask & ~forest_mask).sum()),
        "forest_only": int((forest_mask & ~iqr_mask).sum()),
        "neither": int(len(iqr_mask) - either),
        "either": either,
        "agreement": number(both / either) if either else None,
        "both_rows": [int(i) + 1 for i in np.flatnonzero(iqr_mask & forest_mask)[:MAX_RECORDS]],
        "note": "IQR judges one column at a time against fixed bounds. Isolation Forest scores whole rows "
                "relative to the rest of the data. Disagreement between them is expected.",
    }
