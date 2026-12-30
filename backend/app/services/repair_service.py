"""Repair actions as pure functions: DataFrame in, new DataFrame out. Nothing is saved here."""
from collections.abc import Callable

import numpy as np
import pandas as pd
from pandas.api import types as pdt

from app.core.errors import InvalidInput
from app.services.quality_service import assess_quality
from app.utils.column_types import (category_variants, is_text, numeric_columns, parse_boolean, parse_date,
                                    parse_number)
from app.utils.values import as_float, cell, counted, number, records

SAMPLE = 50


def _column(frame: pd.DataFrame, params: dict) -> str:
    name = params.get("column")
    if name not in frame.columns:
        raise InvalidInput(f"Unknown column '{name}'.")
    return name


def _with(frame: pd.DataFrame, name: str, series: pd.Series) -> pd.DataFrame:
    result = frame.copy()
    result[name] = series
    return result


def _fill(series: pd.Series, value) -> pd.Series:
    if pdt.is_integer_dtype(series) and float(value) != int(value):
        series = series.astype("float64")  # a fractional median must not be truncated
    elif pdt.is_integer_dtype(series):
        value = int(value)
    return series.fillna(value)


def impute_median(frame: pd.DataFrame, params: dict) -> pd.DataFrame:
    name = _column(frame, params)
    if name not in numeric_columns(frame):
        raise InvalidInput(f"'{name}' is not numeric, so it has no median.")
    values = as_float(frame[name])
    if np.isnan(values).all():
        raise InvalidInput(f"'{name}' has no values to take a median from.")
    return _with(frame, name, _fill(frame[name], float(np.nanmedian(values))))


def impute_mode(frame: pd.DataFrame, params: dict) -> pd.DataFrame:
    name = _column(frame, params)
    mode = frame[name].mode()
    if mode.empty:
        raise InvalidInput(f"'{name}' has no values to take a mode from.")
    return _with(frame, name, frame[name].fillna(mode.iloc[0]))


def impute_constant(frame: pd.DataFrame, params: dict) -> pd.DataFrame:
    name = _column(frame, params)
    value = params.get("value")
    if value is None or str(value).strip() == "":
        raise InvalidInput("Enter the value to fill in.")
    series = frame[name]
    if name in numeric_columns(frame):
        parsed = parse_number(str(value))
        if parsed is None:
            raise InvalidInput(f"'{name}' is numeric; '{value}' is not a number.")
        return _with(frame, name, _fill(series, parsed))
    if pdt.is_bool_dtype(series):
        parsed = parse_boolean(str(value))
        if parsed is None:
            raise InvalidInput(f"'{name}' holds true/false values; '{value}' is neither.")
        return _with(frame, name, series.fillna(parsed))
    if pdt.is_datetime64_any_dtype(series):
        raise InvalidInput("Filling a date column with a constant is not supported.")
    return _with(frame, name, series.fillna(str(value)))


def drop_missing_rows(frame: pd.DataFrame, params: dict) -> pd.DataFrame:
    return frame[frame[_column(frame, params)].notna()]


def drop_column(frame: pd.DataFrame, params: dict) -> pd.DataFrame:
    if frame.shape[1] == 1:
        raise InvalidInput("The only column of a dataset cannot be removed.")
    return frame.drop(columns=_column(frame, params))


def remove_duplicates(frame: pd.DataFrame, params: dict) -> pd.DataFrame:
    """Remove repeated rows, either all of them or only the row numbers the reviewer selected."""
    repeated = frame.duplicated(keep="first")
    selected = params.get("rows")
    if selected is None:
        return frame[~repeated]
    positions = {int(r) - 1 for r in selected}
    allowed = set(np.flatnonzero(repeated.to_numpy()).tolist())
    if not positions:
        raise InvalidInput("Select at least one duplicate row to remove.")
    if not positions <= allowed:
        raise InvalidInput("Only rows that repeat an earlier row can be removed as duplicates.")
    return frame.drop(index=frame.index[sorted(positions)])


def convert_type(frame: pd.DataFrame, params: dict) -> pd.DataFrame:
    """Rewrite text values in their column's type.

    With on_error='keep', values that do not convert stay as they are and the column remains text.
    With 'null' they become missing, which lets the column take the new type.
    """
    name = _column(frame, params)
    target, on_error = params.get("target"), params.get("on_error", "keep")
    if target not in ("numeric", "datetime", "boolean") or on_error not in ("keep", "null"):
        raise InvalidInput("Choose a target of numeric, datetime or boolean and 'keep' or 'null' for failures.")
    series = frame[name]
    if not is_text(series):
        raise InvalidInput(f"'{name}' is already stored as {series.dtype}.")
    parsed = {v: _convert(v, target) for v in series.dropna().unique()}
    failed = [v for v, p in parsed.items() if p is None]
    if len(failed) == len(parsed):
        raise InvalidInput(f"No value of '{name}' can be converted to {target}.")
    if target == "datetime":  # dates stay ISO text, which keeps date-only values free of a made-up time
        # Real dates that can be read two ways are never discarded, whatever on_error says.
        result = series.map(lambda v: v if pd.isna(v) else
                            parsed[v] or (v if on_error == "keep" or parse_date(v) else None))
        return _with(frame, name, result.astype("str"))
    if failed and on_error == "keep":
        def rewrite(v):
            if pd.isna(v) or parsed[v] is None:
                return v
            return str(parsed[v]).lower() if target == "boolean" else str(parsed[v])
        return _with(frame, name, series.map(rewrite).astype("str"))
    values = [None if pd.isna(v) else parsed[v] for v in series]
    if target == "boolean":
        dtype = "boolean"
    else:
        whole = all(isinstance(p, int) and abs(p) < 2**63 for p in parsed.values() if p is not None)
        dtype = "Int64" if whole else "float64"
    return _with(frame, name, pd.Series(values, index=series.index, dtype=dtype))


def _convert(value: str, target: str):
    if target == "numeric":
        return parse_number(value)
    if target == "boolean":
        return parse_boolean(value)
    parsed = parse_date(value)
    return parsed[1] if parsed else None


def standardize_categories(frame: pd.DataFrame, params: dict) -> pd.DataFrame:
    name = _column(frame, params)
    if not is_text(frame[name]):
        raise InvalidInput(f"'{name}' is not a text column.")
    mapping = params.get("mapping") or category_variants(frame[name])
    if not isinstance(mapping, dict) or not all(isinstance(v, str) and v.strip() for v in mapping.values()):
        raise InvalidInput("Every replacement must be non-empty text.")
    if not mapping:
        raise InvalidInput(f"'{name}' has no inconsistent spellings.")
    return _with(frame, name, frame[name].replace(mapping))


ACTIONS: dict[str, Callable[[pd.DataFrame, dict], pd.DataFrame]] = {
    "impute_median": impute_median,
    "impute_mode": impute_mode,
    "impute_constant": impute_constant,
    "drop_missing_rows": drop_missing_rows,
    "drop_column": drop_column,
    "remove_duplicates": remove_duplicates,
    "convert_type": convert_type,
    "standardize_categories": standardize_categories,
}


def apply_repair(frame: pd.DataFrame, action: str, params: dict) -> pd.DataFrame:
    """Return the repaired copy. Row labels are kept so callers can see which rows went."""
    if action not in ACTIONS:
        raise InvalidInput(f"Unknown repair action '{action}'.")
    result = ACTIONS[action](frame, params)
    if len(result) == 0:
        raise InvalidInput("This repair would remove every row.")
    return result


def describe(action: str, params: dict) -> str:
    column = params.get("column")
    return {
        "impute_median": f"Fill missing {column} with the median",
        "impute_mode": f"Fill missing {column} with the most frequent value",
        "impute_constant": f"Fill missing {column} with '{params.get('value')}'",
        "drop_missing_rows": f"Remove rows where {column} is missing",
        "drop_column": f"Remove the column {column}",
        "remove_duplicates": "Remove duplicate rows" if params.get("rows") is None
        else f"Remove {counted(len(params['rows']), 'selected duplicate row')}",
        "convert_type": f"Convert {column} to {params.get('target')}",
        "standardize_categories": f"Standardise spellings in {column}",
    }.get(action, action)


def changed_cells(before: pd.Series, after: pd.Series) -> pd.Series:
    a, b = before.map(cell).astype(object), after.map(cell).astype(object)
    return ~((a == b) | (a.isna() & b.isna()))


def build_preview(before: pd.DataFrame, after: pd.DataFrame, weights: dict, rules: dict) -> dict:
    """Compare the two states cell by cell on the rows and columns they share."""
    removed_rows = before.index.difference(after.index)
    removed_columns = [c for c in before.columns if c not in after.columns]
    changes, changed_total, by_column = [], 0, []
    kept = before.loc[after.index]
    for name in after.columns:
        mask = changed_cells(kept[name], after[name])
        count = int(mask.sum())
        dtype_change = str(before[name].dtype) != str(after[name].dtype)
        if not count and not dtype_change:
            continue
        changed_total += count
        by_column.append({
            "column": name, "changed": count,
            "type_before": str(before[name].dtype), "type_after": str(after[name].dtype),
            "missing_before": int(kept[name].isna().sum()), "missing_after": int(after[name].isna().sum()),
            "mean_before": number(np.nanmean(as_float(before[name]))) if _has_mean(before[name]) else None,
            "mean_after": number(np.nanmean(as_float(after[name]))) if _has_mean(after[name]) else None,
        })
        for index in mask.index[mask][:max(0, SAMPLE - len(changes))]:
            changes.append({"row": int(index) + 1, "column": name,
                            "before": cell(kept.at[index, name]), "after": cell(after.at[index, name])})
    quality_before = assess_quality(before, weights, rules)["score"]
    quality_after = assess_quality(after.reset_index(drop=True), weights, rules)["score"]
    return {
        "rows_before": len(before), "rows_after": len(after),
        "columns_before": before.shape[1], "columns_after": after.shape[1],
        "changed_cells": changed_total, "columns": by_column, "changes": changes,
        "removed_rows": len(removed_rows), "removed_row_sample": records(before.loc[removed_rows[:SAMPLE]]),
        "removed_columns": removed_columns,
        "quality_before": quality_before, "quality_after": quality_after,
        "has_effect": bool(changed_total or len(removed_rows) or removed_columns or by_column),
    }


def _has_mean(series: pd.Series) -> bool:
    return pdt.is_numeric_dtype(series) and not pdt.is_bool_dtype(series) and bool(series.notna().any())
