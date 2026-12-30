"""Pipeline failure-risk estimation with a Random Forest trained on labelled execution history.

The risk score follows R(x) = (1/T) * sum_t I(h_t(x) = failure): the share of trees that vote for
failure. It is deliberately not called a probability, because it has not been calibrated.
"""
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (average_precision_score, confusion_matrix, f1_score, precision_score,
                             recall_score, roc_auc_score, roc_curve)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

from app.core.errors import InvalidInput
from app.services.isolation_forest_service import feature_matrix, preprocessor
from app.utils.column_types import infer_type, numeric_columns, order_key
from app.utils.values import cell, counted, number, records

MIN_ROWS = 50
MIN_PER_CLASS = 10
MAX_ONE_HOT = 20
MAX_CATEGORY_LEVELS = 200
MAX_RECORDS = 200
FAILURE_WORDS = {"1", "true", "yes", "failed", "failure", "fail", "error"}
TARGET_HINTS = ("fail", "status", "outcome", "result", "label", "success")
HISTORY_REQUIRED = (
    "Failure risk can only be learned from past executions whose outcome is known. Upload a history with one "
    "row per run, a column that states whether the run failed, and columns describing the run "
    "(duration, volume, retries and so on). Without it DataX shows no risk estimate."
)


def suggest_setup(frame: pd.DataFrame) -> dict:
    """Describe each column's possible role, so that the user can confirm the training setup."""
    columns = []
    for name in frame.columns:
        kind = infer_type(frame[name])
        distinct = int(frame[name].nunique())
        numeric = name in numeric_columns(frame)
        orderable = kind.semantic == "datetime" or kind.expected == "datetime" or (
            numeric and kind.semantic != "identifier" and any(w in str(name).lower() for w in ("time", "date", "epoch")))
        usable = (numeric and kind.semantic != "identifier") or kind.semantic == "boolean" or (
            kind.semantic == "categorical" and distinct <= MAX_CATEGORY_LEVELS)
        columns.append({
            "name": name, "type": kind.semantic, "distinct": distinct,
            "can_be_target": 2 <= distinct <= 10,
            "can_be_time": orderable, "can_be_feature": usable and not orderable,
            "values": [str(cell(v)) for v in frame[name].dropna().unique()[:10]] if distinct <= 10 else [],
        })
    targets = [c for c in columns if c["can_be_target"] and any(h in c["name"].lower() for h in TARGET_HINTS)]
    target = targets[0] if targets else None
    failure = next((v for v in target["values"] if v.casefold() in FAILURE_WORDS), None) if target else None
    time_column = next((c["name"] for c in columns if c["can_be_time"]), None)
    return {
        "columns": columns,
        "suggested": {
            "target": target["name"] if target else None,
            "failure_value": failure,
            "time_column": time_column,
            "features": [c["name"] for c in columns if c["can_be_feature"] and c is not target],
        },
        "message": None if target else HISTORY_REQUIRED,
    }


def vote_fraction(model: Pipeline, features: pd.DataFrame) -> np.ndarray:
    """Share of trees whose own majority class is failure (class 1)."""
    forest: RandomForestClassifier = model.named_steps["forest"]
    prepared = model.named_steps["prepare"].transform(features)
    failure_index = list(forest.classes_).index(1)
    return np.mean([tree.predict(prepared) == failure_index for tree in forest.estimators_], axis=0)


def train(frame: pd.DataFrame, target: str, failure_value: str, features: list[str],
          time_column: str | None = None, test_fraction: float = 0.25, n_estimators: int = 300,
          max_depth: int | None = None, min_samples_leaf: int = 2, balance_classes: bool = True,
          threshold: float = 0.5, random_state: int = 42) -> tuple[dict, dict]:
    """Fit on the training part, evaluate on the held-out part. Returns (artifact, evaluation)."""
    warnings: list[str] = []
    unknown = [c for c in (target, *features, *([time_column] if time_column else [])) if c not in frame.columns]
    if unknown:
        raise InvalidInput(f"Unknown columns: {', '.join(unknown)}.")
    if target in features:
        raise InvalidInput("The failure label cannot also be an input feature.")
    if time_column in features:
        raise InvalidInput("The time column orders the runs and cannot also be an input feature.")
    if not features:
        raise InvalidInput("Select at least one input feature.")

    labels = frame[target].map(lambda v: None if pd.isna(v) else str(cell(v))).astype(object)
    if failure_value not in set(labels.dropna()):
        raise InvalidInput(f"The value '{failure_value}' does not occur in '{target}'.")
    labelled = labels.notna()
    if (~labelled).any():
        warnings.append(f"Left out {counted(int((~labelled).sum()), 'run')} without a label.")
    data = frame[labelled]
    y = (labels[labelled] == failure_value).astype(int)

    if time_column:
        try:
            order = order_key(data[time_column])
        except ValueError as exc:
            raise InvalidInput(f"'{time_column}' cannot order the runs: {exc}.") from exc
        if order.isna().any():
            warnings.append(f"Left out {counted(int(order.isna().sum()), 'run')} without an unambiguous time.")
        order = order.dropna().sort_values(kind="stable")
        data, y = data.loc[order.index], y.loc[order.index]

    failures, successes = int(y.sum()), int((y == 0).sum())
    if len(y) < MIN_ROWS or min(failures, successes) < MIN_PER_CLASS:
        raise InvalidInput(
            f"Not enough labelled history: {len(y):,} usable runs, {failures:,} failed and {successes:,} succeeded. "
            f"At least {MIN_ROWS} runs with {MIN_PER_CLASS} of each outcome are needed.")

    numeric = [c for c in features if c in numeric_columns(frame)]
    encoded = [c for c in features if c not in numeric]
    for c in encoded:
        levels = data[c].nunique()
        if levels > MAX_CATEGORY_LEVELS:
            raise InvalidInput(f"'{c}' has {levels:,} distinct text values, too many for a categorical feature.")

    if time_column:
        cut = int(round(len(data) * (1 - test_fraction)))
        # Runs sharing the boundary timestamp stay together, so the test period starts strictly later.
        keys = order.to_numpy()
        cut = int(np.searchsorted(keys, keys[min(cut, len(keys) - 1)], side="left")) or cut
        train_index, test_index = data.index[:cut], data.index[cut:]
        split = {"method": "chronological",
                 "description": f"Trained on the earliest {len(train_index):,} runs, tested on the latest {len(test_index):,}.",
                 "test_starts_at": str(cell(data[time_column].iloc[cut]))}
    else:
        train_index, test_index = train_test_split(data.index, test_size=test_fraction, stratify=y,
                                                   random_state=random_state)
        split = {"method": "stratified random",
                 "description": f"Trained on {len(train_index):,} random runs, tested on the other {len(test_index):,}."}
        warnings.append("No time column was chosen, so the split is random. If runs are time-dependent, "
                        "these metrics can be better than what you would see on future runs.")
    y_train, y_test = y.loc[train_index], y.loc[test_index]
    if y_train.nunique() < 2:
        raise InvalidInput("The training period contains only one outcome. Choose a different test share.")

    usable = [c for c in features if data.loc[train_index, c].nunique() >= 2]
    dropped = [c for c in features if c not in usable]
    if dropped:
        warnings.append(f"Constant during training and left out: {', '.join(dropped)}.")
    if not usable:
        raise InvalidInput("None of the selected features vary in the training runs.")
    numeric, encoded = [c for c in numeric if c in usable], [c for c in encoded if c in usable]
    warnings += _leakage_warnings(data.loc[train_index], y_train, numeric, encoded)

    x = feature_matrix(data, numeric, encoded)
    x_train, x_test = x.loc[train_index], x.loc[test_index]
    model = Pipeline([
        ("prepare", preprocessor(numeric, encoded, MAX_ONE_HOT)),
        ("forest", RandomForestClassifier(
            n_estimators=n_estimators, max_depth=max_depth, min_samples_leaf=min_samples_leaf,
            class_weight="balanced" if balance_classes else None, random_state=random_state)),
    ])
    model.fit(x_train, y_train)
    risk = vote_fraction(model, x_test)
    evaluation = _evaluate(y_test.to_numpy(), risk, threshold)
    evaluation.update({
        "split": split,
        "train_runs": len(train_index), "test_runs": len(test_index),
        "class_balance": {
            "train": {"failed": int(y_train.sum()), "succeeded": int((y_train == 0).sum())},
            "test": {"failed": int(y_test.sum()), "succeeded": int((y_test == 0).sum())}},
        "importance": _importance(model, x_test, y_test, numeric, encoded, evaluation["roc_auc"], random_state),
        "warnings": warnings + evaluation["warnings"],
    })
    config = {
        "target": target, "failure_value": failure_value, "features": [*numeric, *encoded],
        "numeric_features": numeric, "encoded_features": encoded, "time_column": time_column,
        "test_fraction": test_fraction, "n_estimators": n_estimators, "max_depth": max_depth,
        "min_samples_leaf": min_samples_leaf, "balance_classes": balance_classes, "threshold": threshold,
        "random_state": random_state,
        "levels": {c: sorted({str(v) for v in data[c].dropna().unique()})[:50] for c in encoded},
        "typical": {c: number(np.nanmedian(x_train[c])) for c in numeric},
    }
    return {"model": model, "config": config}, evaluation


def _evaluate(actual: np.ndarray, risk: np.ndarray, threshold: float) -> dict:
    predicted = (risk >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(actual, predicted, labels=[0, 1]).ravel()
    warnings = []
    both = len(np.unique(actual)) == 2
    if not both:
        warnings.append("The test period contains only one outcome, so ROC-AUC and PR-AUC are undefined.")
    elif actual.sum() < 20:
        warnings.append(f"The test period contains only {int(actual.sum())} failures, so the metrics are imprecise.")
    prevalence = float(actual.mean())
    curve = []
    if both:
        fpr, tpr, _ = roc_curve(actual, risk)
        keep = np.unique(np.linspace(0, len(fpr) - 1, min(60, len(fpr))).astype(int))
        curve = [{"fpr": number(fpr[i], 4), "tpr": number(tpr[i], 4)} for i in keep]
    return {
        "threshold": threshold,
        "precision": number(precision_score(actual, predicted, zero_division=0)),
        "recall": number(recall_score(actual, predicted, zero_division=0)),
        "f1": number(f1_score(actual, predicted, zero_division=0)),
        "accuracy": number(float((actual == predicted).mean())),
        "roc_auc": number(roc_auc_score(actual, risk)) if both else None,
        "pr_auc": number(average_precision_score(actual, risk)) if both else None,
        "confusion": {"tp": int(tp), "fp": int(fp), "fn": int(fn), "tn": int(tn)},
        "roc_curve": curve,
        "baseline": {
            "description": "Always predicting failure: precision equals the failure rate and recall is 1. "
                           "Ranking runs at random gives ROC-AUC 0.5 and PR-AUC equal to the failure rate.",
            "precision": number(prevalence), "recall": 1.0 if prevalence else 0.0,
            "f1": number(2 * prevalence / (1 + prevalence)), "roc_auc": 0.5, "pr_auc": number(prevalence),
            "majority_accuracy": number(max(prevalence, 1 - prevalence)),
        },
        "warnings": warnings,
    }


def _leakage_warnings(data: pd.DataFrame, y: pd.Series, numeric: list[str], encoded: list[str]) -> list[str]:
    """Flag features that separate the outcomes almost perfectly on their own."""
    suspects = []
    for c in (*numeric, *encoded):
        if c in numeric:
            values = data[c].astype("float64")
            signal = values.fillna(values.median())
        else:
            groups = data[c].astype(str)
            signal = groups.map(y.groupby(groups).mean())
            if data[c].nunique() > len(data) / 10:
                continue  # with few runs per level this check would be meaningless
        auc = roc_auc_score(y, signal)
        if max(auc, 1 - auc) > 0.98:
            suspects.append(c)
    if not suspects:
        return []
    return [f"{', '.join(suspects)} {'separates' if len(suspects) == 1 else 'separate'} failed from successful runs almost perfectly. Check that the value "
            "is known before a run finishes; otherwise the metrics are inflated by leakage."]


def _importance(model: Pipeline, x_test: pd.DataFrame, y_test: pd.Series, numeric: list[str],
                encoded: list[str], base_auc: float | None, seed: int) -> list[dict]:
    """Impurity importance, summed per original feature, plus the test ROC-AUC lost by shuffling it."""
    names = model.named_steps["prepare"].get_feature_names_out()
    owners = []
    for name in names:
        block, rest = name.split("__", 1)
        owners.append(rest if block == "numeric" else
                      max((c for c in encoded if rest.startswith(f"{c}_")), key=len))
    impurity: dict[str, float] = {}
    for owner, value in zip(owners, model.named_steps["forest"].feature_importances_):
        impurity[owner] = impurity.get(owner, 0.0) + float(value)
    rng = np.random.default_rng(seed)
    result = []
    for c in (*numeric, *encoded):
        drop = None
        if base_auc is not None:
            losses = []
            for _ in range(3):
                shuffled = x_test.copy()
                shuffled[c] = rng.permutation(shuffled[c].to_numpy())
                losses.append(base_auc - roc_auc_score(y_test, vote_fraction(model, shuffled)))
            drop = number(np.mean(losses), 4)
        result.append({"feature": c, "importance": number(impurity.get(c, 0.0), 4), "auc_drop": drop})
    return sorted(result, key=lambda r: -r["importance"])


def score_runs(artifact: dict, frame: pd.DataFrame, group_column: str | None = None) -> dict:
    """Estimate risk for every row of a dataset that has the model's input columns."""
    config = artifact["config"]
    numeric, encoded = config["numeric_features"], config["encoded_features"]
    missing = [c for c in config["features"] if c not in frame.columns]
    if missing:
        raise InvalidInput(f"The dataset lacks columns the model needs: {', '.join(missing)}.")
    not_numeric = [c for c in numeric if c not in numeric_columns(frame)]
    if not_numeric:
        raise InvalidInput(f"These columns must be numeric, as they were in training: {', '.join(not_numeric)}.")
    if group_column and group_column not in frame.columns:
        raise InvalidInput(f"Unknown pipeline column '{group_column}'.")
    risk = vote_fraction(artifact["model"], feature_matrix(frame, numeric, encoded))
    threshold = config["threshold"]
    elevated = risk >= threshold

    order = np.argsort(-risk, kind="stable")[:MAX_RECORDS]
    counts, edges = np.histogram(risk, bins=10, range=(0, 1))
    groups = []
    if group_column:
        sequence = np.arange(len(frame), dtype=float)
        time_column = config["time_column"]
        if time_column and time_column in frame.columns:
            sequence = order_key(frame[time_column]).to_numpy()
        table = pd.DataFrame({"group": frame[group_column].astype(object).to_numpy(), "risk": risk,
                              "elevated": elevated, "sequence": sequence}).dropna(subset=["group"])
        for name, part in table.groupby("group", sort=True):
            timed = part.dropna(subset=["sequence"])
            latest = timed.loc[timed["sequence"].idxmax()] if len(timed) else part.iloc[-1]
            groups.append({"name": str(cell(name)), "runs": len(part), "mean_risk": number(part["risk"].mean(), 4),
                           "latest_risk": number(latest["risk"], 4), "elevated_runs": int(part["elevated"].sum()),
                           "elevated": bool(latest["elevated"])})
        groups.sort(key=lambda g: -g["latest_risk"])
    return {
        "runs": len(frame), "threshold": threshold, "elevated": int(elevated.sum()),
        "mean_risk": number(risk.mean(), 4), "group_column": group_column, "groups": groups[:200],
        "distribution": [{"from": number(a, 3), "to": number(b, 3), "count": int(n)}
                         for a, b, n in zip(edges[:-1], edges[1:], counts)],
        "records": [{**record, "_risk": number(risk[i], 4), "_elevated": bool(elevated[i])}
                    for i, record in zip(order, records(frame.iloc[order]))],
        "note": "The risk score is the share of trees voting for failure. It ranks runs by risk but is not a "
                "calibrated probability: 0.7 does not mean a 70% chance of failure.",
    }
