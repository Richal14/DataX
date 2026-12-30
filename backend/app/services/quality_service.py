"""Configurable data quality score.

    Q = sum(w_i * s_i),   s_i in [0, 1],   sum(w_i) = 1,   reported as 100 * Q

Dimension scores
    completeness  1 - missing cells / all cells
    uniqueness    mean of (1 - repeated rows / rows) and, for each column the user marked as
                  unique, (distinct values / non-missing values)
    validity      1 - invalid cells / non-missing cells, where a cell is invalid when it does not
                  parse as its column's dominant type or breaks a user-defined rule
    consistency   1 - non-standard cells / non-missing cells of the text columns, where a cell is
                  non-standard when it differs from the dominant spelling only by case or
                  whitespace, or uses a minority date or true/false notation

The score is an application-specific indicator, not an industry standard.
"""
import math

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
from pandas.api import types as pdt

from app.core.errors import InvalidInput
from app.utils.column_types import (category_variants, date_formats, infer_type, is_text, parse_date)
from app.utils.values import as_float, counted, number, written

DIMENSIONS = ("completeness", "uniqueness", "validity", "consistency")
DEFAULT_WEIGHTS = {"completeness": 0.35, "uniqueness": 0.2, "validity": 0.25, "consistency": 0.2}


def validate_weights(weights: dict) -> dict[str, float]:
    if set(weights) != set(DIMENSIONS):
        raise InvalidInput(f"Weights are required for exactly these dimensions: {', '.join(DIMENSIONS)}.")
    values = {d: float(weights[d]) for d in DIMENSIONS}
    if any(not math.isfinite(v) or v < 0 or v > 1 for v in values.values()):
        raise InvalidInput("Every weight must be between 0 and 1.")
    if abs(sum(values.values()) - 1) > 1e-6:
        raise InvalidInput(f"Weights must sum to 1; they sum to {sum(values.values()):.4g}.")
    return values


def validate_rules(rules: dict, frame: pd.DataFrame) -> dict:
    """Check user rules against the data so that a bad rule fails on saving, not while scoring."""
    cleaned = {}
    for column, rule in rules.items():
        if column not in frame.columns:
            raise InvalidInput(f"Rule refers to an unknown column '{column}'.")
        rule = {k: v for k, v in rule.items() if v not in (None, "", [], False)}
        if not rule:
            continue
        numeric = pdt.is_numeric_dtype(frame[column]) and not pdt.is_bool_dtype(frame[column])
        if ("min" in rule or "max" in rule) and not numeric:
            raise InvalidInput(f"'{column}' is not numeric, so it cannot have a minimum or maximum.")
        if "min" in rule and "max" in rule and rule["min"] > rule["max"]:
            raise InvalidInput(f"'{column}': the minimum is greater than the maximum.")
        if "pattern" in rule:
            try:
                _matches(["x"], rule["pattern"])
            except pa.ArrowInvalid as exc:
                raise InvalidInput(f"'{column}': the pattern is not a valid RE2 expression.") from exc
        cleaned[column] = rule
    return cleaned


def _matches(values: list[str], pattern: str) -> list[bool]:
    # RE2 runs in linear time, so a user-supplied pattern cannot stall the server.
    return pc.match_substring_regex(pa.array(values, pa.string()), f"^(?:{pattern})$").to_pylist()


def invalid_mask(series: pd.Series, rule: dict | None = None) -> tuple[np.ndarray, dict[str, int]]:
    """Cells that break the column's dominant type or a rule, with a count per reason."""
    mask = np.zeros(len(series), dtype=bool)
    reasons: dict[str, int] = {}
    present = series.notna().to_numpy()

    def add(broken: np.ndarray, reason: str) -> None:
        broken = broken & present
        if broken.any():
            reasons[reason] = int(broken.sum())
            mask[broken] = True

    kind = infer_type(series)
    if kind.invalid_values:
        add(series.isin(list(kind.invalid_values)).to_numpy(), f"not a plain {kind.expected} value")
    rule = rule or {}
    if "min" in rule or "max" in rule:
        if pdt.is_numeric_dtype(series):
            values = as_float(series)
            with np.errstate(invalid="ignore"):
                if "min" in rule:
                    add(values < rule["min"], f"below the minimum {written(rule['min'])}")
                if "max" in rule:
                    add(values > rule["max"], f"above the maximum {written(rule['max'])}")
    if "allowed" in rule or "pattern" in rule:
        text = series.map(lambda v: None if pd.isna(v) else str(v)).astype(object)
        distinct = [v for v in text.dropna().unique()]
        if "allowed" in rule:
            allowed = {str(v) for v in rule["allowed"]}
            add(text.isin([v for v in distinct if v not in allowed]).to_numpy(), "outside the allowed values")
        if "pattern" in rule and distinct:
            failing = [v for v, ok in zip(distinct, _matches(distinct, rule["pattern"])) if not ok]
            add(text.isin(failing).to_numpy(), "does not match the pattern")
    return mask, reasons


def inconsistent_count(series: pd.Series) -> tuple[int, str]:
    """Cells written in a minority notation, and a description. Non-text columns have none."""
    if not is_text(series):
        return 0, ""
    kind = infer_type(series)
    if kind.semantic == "identifier" or kind.semantic == "empty" or kind.expected == "numeric":
        return 0, ""
    if kind.expected == "datetime":
        formats = date_formats(series)
        minority = sum(formats.values()) - max(formats.values())
        return minority, f"{len(formats)} date formats in use" if minority else ""
    counts = series.dropna().value_counts()
    if kind.expected == "boolean":
        spellings: dict[str, int] = {}
        for value, count in counts.items():
            if value not in kind.invalid_values:
                word = value.strip().casefold()
                family = {"true": "true/false", "false": "true/false", "yes": "yes/no", "no": "yes/no"}
                spellings[family.get(word, "y/n")] = spellings.get(family.get(word, "y/n"), 0) + int(count)
        minority = sum(spellings.values()) - max(spellings.values())
        return minority, f"mixed {' and '.join(spellings)} notation" if minority else ""
    mapping = category_variants(series)
    count = int(sum(counts[v] for v in mapping))
    return count, f"{counted(len(mapping), 'spelling')} {'differs' if len(mapping) == 1 else 'differ'} only by case or whitespace" if count else ""


def assess_quality(frame: pd.DataFrame, weights: dict | None = None, rules: dict | None = None) -> dict:
    weights = validate_weights(weights or DEFAULT_WEIGHTS)
    rules = {c: r for c, r in (rules or {}).items() if c in frame.columns}
    rows = len(frame)
    cells = frame.size
    duplicates = int(frame.duplicated().sum())

    columns = []
    text_cells = inconsistent_cells = invalid_cells = present_cells = 0
    for name in frame.columns:
        series = frame[name]
        present = int(series.notna().sum())
        mask, reasons = invalid_mask(series, rules.get(name))
        invalid = int(mask.sum())
        inconsistent, description = inconsistent_count(series)
        present_cells += present
        invalid_cells += invalid
        if is_text(series):
            text_cells += present
            inconsistent_cells += inconsistent
        columns.append({
            "column": name,
            "missing": rows - present,
            "invalid": invalid,
            "invalid_reasons": reasons,
            "inconsistent": inconsistent,
            "inconsistent_reason": description,
            "completeness": present / rows,
            "validity": 1 - invalid / present if present else 1.0,
            "consistency": 1 - inconsistent / present if present else 1.0,
        })

    row_uniqueness = 1 - duplicates / rows
    keys = {}
    for name, rule in rules.items():
        if rule.get("unique"):
            present = frame[name].dropna()
            keys[name] = present.nunique() / len(present) if len(present) else 1.0
    scores = {
        "completeness": 1 - sum(c["missing"] for c in columns) / cells,
        "uniqueness": float(np.mean([row_uniqueness, *keys.values()])),
        "validity": 1 - invalid_cells / present_cells if present_cells else 1.0,
        "consistency": 1 - inconsistent_cells / text_cells if text_cells else 1.0,
    }

    # Uniqueness describes rows, so column scores reweight the three remaining dimensions.
    column_dimensions = ("completeness", "validity", "consistency")
    column_weight = sum(weights[d] for d in column_dimensions)
    for column in columns:
        column["score"] = number(100 * (
            sum(weights[d] * column[d] for d in column_dimensions) / column_weight if column_weight
            else np.mean([column[d] for d in column_dimensions])))
        for d in column_dimensions:
            column[d] = number(column[d])

    def worst(field: str) -> str:
        ranked = sorted((c for c in columns if c[field]), key=lambda c: -c[field])[:3]
        return ", ".join(f"{c['column']} ({c[field]:,})" for c in ranked)

    missing_cells = sum(c["missing"] for c in columns)
    key_text = "".join(f" Key column '{k}' is {v:.1%} distinct." for k, v in keys.items())
    explanations = {
        "completeness": f"{missing_cells:,} of {cells:,} cells are missing. Most affected: {worst('missing')}."
        if missing_cells else "No cells are missing.",
        "uniqueness": (f"{duplicates:,} of {rows:,} rows repeat an earlier row exactly."
                       if duplicates else "No row repeats another exactly.") + key_text,
        "validity": f"{invalid_cells:,} of {present_cells:,} non-missing cells break their column's type or a rule. "
                    f"Most affected: {worst('invalid')}."
        if invalid_cells else "Every value matches its column's type and the rules you defined.",
        "consistency": f"{inconsistent_cells:,} of {text_cells:,} text cells use a minority notation. "
                       f"Most affected: {worst('inconsistent')}."
        if inconsistent_cells else ("No conflicting notations were found." if text_cells
                                    else "There are no text columns, so nothing can conflict."),
    }
    total = sum(weights[d] * scores[d] for d in DIMENSIONS)
    return {
        "score": round(100 * total, 2),
        "formula": "Q = Σ(wᵢ × sᵢ), Σwᵢ = 1, shown as Q × 100",
        "weights": weights,
        "rules": rules,
        "dimensions": [{
            "name": d,
            "score": number(scores[d]),
            "weight": weights[d],
            "contribution": round(100 * weights[d] * scores[d], 2),
            "points_lost": round(100 * weights[d] * (1 - scores[d]), 2),
            "explanation": explanations[d],
        } for d in DIMENSIONS],
        "columns": columns,
        "disclaimer": "This score is specific to the weights and rules configured here. "
                      "It is not a universal or industry-standard measure.",
    }
