"""Conversions between pandas/NumPy values and JSON-safe Python values."""
import math
from datetime import date, datetime

import numpy as np
import pandas as pd


def cell(value):
    """Turn one cell into something JSON can carry. Missing and non-finite values become None."""
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, (datetime, date, pd.Timestamp)):
        return value.isoformat()
    return str(value)


def number(value, digits: int = 6):
    """Round to significant digits for storage and display; None when not finite."""
    if value is None or pd.isna(value) or not math.isfinite(value):
        return None
    if value == 0:
        return 0.0
    return round(float(value), max(0, digits - 1 - math.floor(math.log10(abs(value)))))


def written(value, digits: int = 6) -> str:
    """A number as people write it: 1,100,000 rather than 1.1e+06. Whole digits are never rounded away."""
    value = number(value, max(digits, 15 if value == int(value) else digits)) if value else 0
    if not value:
        return "0"
    if abs(value) < 0.0001:
        return f"{value:.3g}"
    text = f"{value:,.{max(0, digits - 1 - math.floor(math.log10(abs(value))))}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def counted(n: int, one: str, many: str | None = None) -> str:
    """'1 row', '1,200 rows'."""
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def records(frame: pd.DataFrame) -> list[dict]:
    """Rows as dictionaries, each with its 1-based row number under ``_row``."""
    columns = list(frame.columns)
    return [
        {"_row": int(index) + 1, **{c: cell(v) for c, v in zip(columns, row)}}
        for index, row in zip(frame.index, frame.itertuples(index=False, name=None))
    ]


def as_float(series: pd.Series) -> np.ndarray:
    """Numeric column as float64 with NaN for missing or infinite values."""
    values = series.to_numpy(dtype="float64", na_value=np.nan)
    return np.where(np.isfinite(values), values, np.nan)
