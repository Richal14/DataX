"""Column type inference and value parsing shared by profiling, scoring, diagnostics and repair.

Work is done on each column's *distinct* values, so cost follows cardinality and not row count.
"""
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache

import pandas as pd
from pandas.api import types as pdt

from app.utils.values import as_float

REMEMBERED = 200_000  # distinct values. Several steps of one analysis ask about the same ones

NUMBER = re.compile(r"[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?")
LEADING_ZERO = re.compile(r"[+-]?0\d")
FORMATTED = re.compile(r"[+-]?\s*[$€£₹]?\s*(\d{1,3}(,\d{3})+|\d+)(\.\d+)?")
IDENTIFIER_NAME = re.compile(r"(^|[_\s-])(id|uuid|guid|key)$|[a-z](Id|ID)$", re.ASCII)
IDENTIFIER_NAME_LOWER = re.compile(r"(^|[_\s-])(id|uuid|guid|key)$")

TRUE_WORDS, FALSE_WORDS = {"true", "yes", "y"}, {"false", "no", "n"}
DATE_FORMATS = {
    "YYYY-MM-DD": ("%Y-%m-%d",),
    "YYYY/MM/DD": ("%Y/%m/%d",),
    "DD Mon YYYY": ("%d %b %Y", "%d %B %Y", "%d-%b-%Y"),
    "Mon DD, YYYY": ("%b %d, %Y", "%B %d, %Y"),
}
ISO_DATETIME = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
NUMERIC_DATE = re.compile(r"(\d{1,2})([/-])(\d{1,2})\2(\d{4})")

# A text column is treated as a "damaged" typed column when at least this share of its
# values parse as the type. Below it, the column is considered genuinely textual.
EXPECTED_TYPE_SHARE = {"numeric": 0.6, "datetime": 0.6, "boolean": 0.8}
MAX_CATEGORIES = 50


def parse_number(text: str) -> float | int | None:
    """Parse plain numbers plus thousands separators and a leading currency symbol."""
    text = text.strip()
    if not NUMBER.fullmatch(text):
        if not FORMATTED.fullmatch(text):
            return None
        text = re.sub(r"[$€£₹,\s]", "", text)
    if re.fullmatch(r"[+-]?\d+", text):
        return int(text)
    value = float(text)
    return value if abs(value) != float("inf") else None


def parse_boolean(text: str) -> bool | None:
    word = text.strip().casefold()
    return True if word in TRUE_WORDS else False if word in FALSE_WORDS else None


@lru_cache(maxsize=REMEMBERED)
def parse_date(text: str) -> tuple[str, str | None] | None:
    """Return (format label, ISO value). The ISO value is None when day and month are ambiguous."""
    text = text.strip()
    if ISO_DATETIME.match(text):
        try:
            return "YYYY-MM-DD hh:mm", datetime.fromisoformat(text).isoformat()
        except ValueError:
            return None
    numeric = NUMERIC_DATE.fullmatch(text)
    if numeric:
        first, second, year = int(numeric[1]), int(numeric[3]), int(numeric[4])
        if first <= 12 and second <= 12 and first != second and first and second:
            return "NN/NN/YYYY", None
        day, month = (first, second) if first > 12 or first == second else (second, first)
        try:
            return "NN/NN/YYYY", datetime(year, month, day).date().isoformat()
        except ValueError:
            return None
    if not (6 <= len(text) <= 20 and any(ch.isdigit() for ch in text)):
        return None
    for label, patterns in DATE_FORMATS.items():
        for pattern in patterns:
            try:
                return label, datetime.strptime(text, pattern).date().isoformat()
            except ValueError:
                continue
    return None


@lru_cache(maxsize=REMEMBERED)
def value_kind(text: str) -> str:
    stripped = text.strip()
    if NUMBER.fullmatch(stripped):
        return "text" if LEADING_ZERO.match(stripped) else "numeric"  # 00123 is a code, not a quantity
    if FORMATTED.fullmatch(stripped):
        return "formatted_number"
    if parse_boolean(stripped) is not None:
        return "boolean"
    if parse_date(stripped):
        return "datetime"
    return "text"


def forget_values() -> None:
    """Release what an analysis remembered, so that no visitor's values stay in memory."""
    parse_date.cache_clear()
    value_kind.cache_clear()


@dataclass
class ColumnType:
    semantic: str  # integer|float|boolean|datetime|categorical|text|identifier|mixed|empty
    expected: str | None = None  # numeric|datetime|boolean when a text column holds typed values
    kinds: dict[str, int] = field(default_factory=dict)  # value kind -> number of cells
    invalid_values: dict[str, int] = field(default_factory=dict)  # raw value -> cells not matching `expected`

    @property
    def invalid_count(self) -> int:
        return sum(self.invalid_values.values())


def looks_like_identifier(name: str, unique: int, non_null: int) -> bool:
    named = IDENTIFIER_NAME.search(name) or IDENTIFIER_NAME_LOWER.search(name.lower())
    return bool(named) and non_null > 0 and unique / non_null >= 0.9


def infer_type(series: pd.Series) -> ColumnType:
    present = series.dropna()
    if present.empty:
        return ColumnType("empty")
    if pdt.is_bool_dtype(series):
        return ColumnType("boolean")
    if pdt.is_datetime64_any_dtype(series):
        return ColumnType("datetime")
    unique = int(present.nunique())
    identifier = looks_like_identifier(str(series.name), unique, len(present))
    if pdt.is_numeric_dtype(series):
        if identifier:
            return ColumnType("identifier")
        return ColumnType("integer" if pdt.is_integer_dtype(series) else "float")

    counts = present.value_counts()
    kind_of = {value: value_kind(value) for value in counts.index}
    kinds: Counter = Counter()
    for value, count in counts.items():
        kinds[kind_of[value]] += int(count)
    kinds = dict(kinds)
    if identifier:
        return ColumnType("identifier", kinds=kinds)

    total = len(present)
    shares = {
        "numeric": (kinds.get("numeric", 0) + kinds.get("formatted_number", 0)) / total,
        "datetime": kinds.get("datetime", 0) / total,
        "boolean": kinds.get("boolean", 0) / total,
    }
    for expected, share in shares.items():
        if share >= EXPECTED_TYPE_SHARE[expected]:
            invalid = {v: int(c) for v, c in counts.items() if kind_of[v] != expected}
            semantic = "mixed" if invalid else {"numeric": "float"}.get(expected, expected)
            return ColumnType(semantic, expected, kinds, invalid)
    categorical = unique <= MAX_CATEGORIES and (unique <= 10 or unique / total <= 0.5)
    return ColumnType("categorical" if categorical else "text", kinds=kinds)


def category_key(value: str) -> str:
    return " ".join(value.split()).casefold()


def category_variants(series: pd.Series) -> dict[str, str]:
    """Map every non-canonical spelling to its canonical one.

    Values are variants of each other when they differ only in letter case or whitespace. The
    canonical form is the most frequent spelling once surplus whitespace is removed.
    """
    counts = series.dropna().value_counts()
    groups: dict[str, Counter] = {}
    for value, count in counts.items():
        groups.setdefault(category_key(value), Counter())[value] += int(count)
    mapping: dict[str, str] = {}
    for spellings in groups.values():
        cleaned: Counter = Counter()
        for value, count in spellings.items():
            cleaned[" ".join(value.split())] += count
        canonical = max(cleaned, key=lambda v: (cleaned[v], v))
        mapping.update({value: canonical for value in spellings if value != canonical})
    return mapping


def date_formats(series: pd.Series) -> dict[str, int]:
    formats: Counter = Counter()
    for value, count in series.dropna().value_counts().items():
        parsed = parse_date(value)
        if parsed:
            formats[parsed[0]] += int(count)
    return dict(formats)


def is_text(series: pd.Series) -> bool:
    return not (pdt.is_numeric_dtype(series) or pdt.is_bool_dtype(series)
                or pdt.is_datetime64_any_dtype(series))


def quantity_columns(frame: pd.DataFrame) -> list[str]:
    """Numeric columns that measure something: booleans and identifiers are left out."""
    return [c for c in frame.columns if infer_type(frame[c]).semantic in ("integer", "float")
            and not is_text(frame[c])]


def numeric_columns(frame: pd.DataFrame) -> list[str]:
    return [c for c in frame.columns
            if pdt.is_numeric_dtype(frame[c]) and not pdt.is_bool_dtype(frame[c])]


def order_key(series: pd.Series) -> pd.Series:
    """Sortable float key for a time-like column (dates, timestamps, or a numeric sequence).

    Values without one unambiguous reading become NaN; callers must report how many.
    """
    if pdt.is_bool_dtype(series):
        raise ValueError("a true/false column cannot define an order")
    if pdt.is_numeric_dtype(series):
        return pd.Series(as_float(series), index=series.index)
    if pdt.is_datetime64_any_dtype(series):
        stamps = pd.to_datetime(series, utc=True)
        return stamps.map(lambda t: t.timestamp() if t is not pd.NaT else float("nan")).astype(float)
    mapping = {}
    for value in series.dropna().unique():
        parsed = parse_date(value)
        if parsed and parsed[1]:
            moment = datetime.fromisoformat(parsed[1])  # pandas would take a millisecond per value
            mapping[value] = (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).timestamp()
    return series.map(mapping).astype(float)
