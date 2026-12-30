"""Reading uploaded files into DataFrames without silently losing anything.

Whatever is normalised on the way in (missing-value tokens, short rows, renamed headers,
nested values) is recorded as a note that is stored with the dataset and shown to the user.
"""
import csv
import io
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from pandas.api import types as pdt

from app.core.config import get_settings
from app.core.errors import InvalidInput, TooLarge, UnsupportedFormat
from app.services.excel_reader import read_excel
from app.utils.column_types import LEADING_ZERO, NUMBER
from app.utils.values import counted

FORMATS = ("csv", "tsv", "xlsx", "xls", "json", "parquet")
EXCEL = ("xlsx", "xls")
MAX_JSON_DEPTH = 5
MISSING_TOKENS = {"", "na", "n/a", "#n/a", "nan", "null", "none"}
INT64_MAX = 2**63 - 1


def detect_format(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix in (".xlsm", ".xlsb"):
        raise UnsupportedFormat(f"'{suffix}' is not supported. In Excel, save the file as .xlsx and upload that.")
    if suffix.removeprefix(".") not in FORMATS:
        raise UnsupportedFormat(f"'{suffix or filename}' is not a supported format. Upload one of: "
                                + ", ".join(f".{f}" for f in FORMATS) + ".")
    return suffix.removeprefix(".")


def read_file(path: Path, file_format: str, sheet: str | None = None) -> tuple[pd.DataFrame, list[str]]:
    """Turn any supported file into one table with clean headers, consistent types and one missing marker."""
    notes: list[str] = []
    if file_format in EXCEL:
        frame = read_excel(path, notes, sheet)
    elif sheet is not None:
        raise InvalidInput("Only Excel files have sheets to choose from.")
    else:
        frame = {"csv": _read_csv, "tsv": _read_tsv, "json": _read_json, "parquet": _read_parquet}[file_format](path, notes)
    if frame.shape[1] == 0 or len(frame) == 0:
        raise InvalidInput("The file has no data rows.")
    _check_shape(len(frame), frame.shape[1])
    frame.columns = _clean_headers(list(frame.columns), notes)
    frame = _normalise(frame, notes, parse_text=file_format in ("csv", "tsv"))
    return frame.reset_index(drop=True), notes


def _check_shape(rows: int, columns: int) -> None:
    settings = get_settings()
    if rows > settings.max_rows:
        raise TooLarge(f"The file has {rows:,} rows; the configured limit is {settings.max_rows:,}.")
    if columns > settings.max_columns:
        raise TooLarge(f"The file has {columns:,} columns; the configured limit is {settings.max_columns:,}.")


def _decode(path: Path, notes: list[str]) -> str:
    raw = path.read_bytes()
    if not raw.strip():
        raise InvalidInput("The file is empty.")
    if encoding := _wide_encoding(raw):
        try:
            return raw.decode(encoding).removeprefix("\ufeff")
        except UnicodeDecodeError as exc:
            raise InvalidInput(f"The file could not be decoded as {encoding.upper()} text. It may be cut short.") from exc
    if b"\x00" in raw:
        raise InvalidInput("The file contains binary data and is not a valid text file.")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        notes.append("The file is not valid UTF-8; it was decoded as Windows-1252/Latin-1. "
                     "Check accented characters.")
        try:
            return raw.decode("cp1252")
        except UnicodeDecodeError:
            return raw.decode("latin-1")


def _wide_encoding(raw: bytes) -> str | None:
    """UTF-16 and UTF-32, by their byte order mark or by the zero bytes that Latin text leaves in them."""
    if raw.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
        return "utf-32"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    sample = raw[:4096]
    zeros = [sample[start::2].count(0) / max(len(sample) // 2, 1) for start in (0, 1)]
    if zeros[1] > 0.7 and zeros[0] < 0.05:
        return "utf-16-le"
    if zeros[0] > 0.7 and zeros[1] < 0.05:
        return "utf-16-be"
    return None


def _delimiter(text: str) -> str:
    """Pick the delimiter that splits the first lines into the most, consistently sized, fields."""
    sample = io.StringIO(text[:65536]).readlines()[:20]
    best, best_score = ",", 0.0
    for candidate in ",;\t|":
        widths = [len(row) for row in csv.reader(sample, delimiter=candidate) if row]
        if not widths or widths[0] < 2:
            continue
        agreement = sum(w == widths[0] for w in widths) / len(widths)
        score = agreement * widths[0]
        if score > best_score:
            best, best_score = candidate, score
    return best


def _read_csv(path: Path, notes: list[str]) -> pd.DataFrame:
    text = _decode(path, notes)
    return _read_delimited(text, _delimiter(text), ",", notes)


def _read_tsv(path: Path, notes: list[str]) -> pd.DataFrame:
    text = _decode(path, notes)
    header = next((line for line in text.splitlines() if line.strip()), "")
    return _read_delimited(text, "\t" if "\t" in header else _delimiter(text), "\t", notes)


def _read_delimited(text: str, delimiter: str, expected: str, notes: list[str]) -> pd.DataFrame:
    if delimiter != expected and (expected == "," or delimiter in text):
        notes.append(f"Detected {'tab' if delimiter == chr(9) else repr(delimiter)} as the field delimiter.")
    csv.field_size_limit(10_000_000)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)
    max_rows = get_settings().max_rows
    header: list[str] | None = None
    rows: list[list] = []
    short = blank = 0
    started = previous = 0
    try:
        for row in reader:
            started, previous = previous + 1, reader.line_num
            if not row:
                blank += 1
                continue
            if header is None:
                header = row
                continue
            if len(row) > len(header):
                raise InvalidInput(
                    f"Line {reader.line_num} has {len(row)} fields but the header has {len(header)}. "
                    "Nothing was imported; fix the line (often an unquoted delimiter) and upload again.")
            if len(row) < len(header):
                short += 1
                row = row + [None] * (len(header) - len(row))
            rows.append(row)
            if len(rows) > max_rows:
                raise TooLarge(f"The file has more than {max_rows:,} rows, the configured limit.")
    except csv.Error as exc:
        raise InvalidInput(f"The CSV could not be parsed near line {reader.line_num}: {exc}") from exc
    # A quote that is never closed swallows every line after it into one cell.
    last = rows[-1] if rows else header
    if last and any(isinstance(v, str) and "\n" in v for v in last) and _ends_inside_quotes(text, started, delimiter):
        raise InvalidInput(f"A quotation mark opened near line {started} is never closed, so the rows after it "
                           "cannot be separated. Nothing was imported; fix the quote and upload again.")
    if header is None or not rows:
        raise InvalidInput("The file has no data rows.")
    if blank:
        notes.append(f"{counted(blank, 'completely blank line')} skipped.")
    if short:
        notes.append(f"{counted(short, 'row')} had fewer fields than the header; the absent fields are recorded as missing.")
    # Positional labels first: headers may repeat, and are cleaned afterwards.
    frame = pd.DataFrame(rows, dtype=object)
    frame.columns = header
    return frame


def _ends_inside_quotes(text: str, first_line: int, delimiter: str) -> bool:
    lines = list(io.StringIO(text, newline=""))[first_line - 1:]
    try:
        for _ in csv.reader(lines, delimiter=delimiter, strict=True):
            pass
    except csv.Error as exc:
        return "unexpected end of data" in str(exc)
    return False


def _read_json(path: Path, notes: list[str]) -> pd.DataFrame:
    text = _decode(path, notes)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        lines = [(i, line) for i, line in enumerate(text.splitlines(), 1) if line.strip()]
        if len(lines) < 2:
            raise InvalidInput(f"Invalid JSON at line {exc.lineno}: {exc.msg}") from exc
        payload = []
        for number, line in lines:
            try:
                payload.append(json.loads(line))
            except json.JSONDecodeError as line_exc:
                raise InvalidInput(f"Invalid JSON at line {number}: {line_exc.msg}") from line_exc
        notes.append("Read as JSON Lines (one record per line).")
    except RecursionError as exc:
        raise InvalidInput("The JSON is nested too deeply.") from exc

    if isinstance(payload, dict):
        payload = _records_in(payload, notes)
        if isinstance(payload, pd.DataFrame):
            return payload
    if not isinstance(payload, list) or not payload or not all(isinstance(r, dict) for r in payload):
        raise InvalidInput("JSON must be an array of objects, JSON Lines, or an object of equal-length arrays.")
    return _flatten(payload, notes)


def _records_in(payload: dict, notes: list[str]) -> list | pd.DataFrame:
    """Find the table inside a JSON object: named records, columns, or the object itself as one record."""
    path: list[str] = []
    left_out: list[str] = []
    level = payload
    while True:
        lists = {k: v for k, v in level.items() if isinstance(v, list)}
        records = [k for k, v in lists.items() if v and all(isinstance(r, dict) for r in v)]
        if len(records) == 1 and len(lists) == 1:
            path.append(records[0])
            left_out += [k for k in level if k != records[0]]
            if len(path) > 1 or left_out:
                notes.append(f"Records were read from '{'.'.join(path)}'"
                             + (f"; other keys are not part of the table and were left out: {', '.join(left_out[:10])}"
                                if left_out else "") + ".")
            return level[records[0]]
        inner = [k for k, v in level.items() if isinstance(v, dict)]
        if lists or len(inner) != 1 or len(path) >= MAX_JSON_DEPTH:
            break
        path.append(inner[0])
        left_out += [k for k in level if k != inner[0]]
        level = level[inner[0]]
    values = list(payload.values())
    if values and all(isinstance(v, list) for v in values) and len({len(v) for v in values}) == 1:
        return pd.DataFrame({k: pd.Series(v, dtype=object) for k, v in payload.items()})
    # {"column": {"0": value, "1": value}}: what pandas writes by default.
    if (values and all(isinstance(v, dict) and v for v in values) and len({tuple(v) for v in values}) == 1
            and all(k.isdigit() for k in values[0])):
        return pd.DataFrame({k: pd.Series(list(v.values()), dtype=object) for k, v in payload.items()})
    return [payload]


def _flatten(records: list[dict], notes: list[str]) -> pd.DataFrame:
    """Nested objects become dotted columns, such as address.city. Arrays stay in one cell as JSON text."""
    literal = {key for record in records for key in record}
    parents: set[str] = set()

    def visit(value: dict, prefix: str, depth: int, row: dict) -> dict:
        for key, item in value.items():
            name = f"{prefix}{key}"
            while name in row or (prefix and name in literal):  # "a.b" may also be a key in its own right
                name += "_2"
            if isinstance(item, dict) and item and depth < MAX_JSON_DEPTH:
                parents.add(name)
                visit(item, f"{name}.", depth + 1, row)
            else:
                row[name] = item
        return row

    rows = [visit(record, "", 1, {}) for record in records]
    columns = dict.fromkeys(key for row in rows for key in row)
    # {"address": null} beside flattened addresses says no more than the empty address columns do.
    names = [c for c in columns if c not in parents or any(row.get(c) is not None for row in rows)]
    _check_shape(len(rows), len(names))
    if parents:
        top = [p for p in dict.fromkeys(p.split(".")[0] for p in sorted(parents))]
        notes.append("Nested objects were spread into columns with dotted names, such as "
                     f"'{next(c for c in names if any(c.startswith(p + '.') for p in parents))}'. Affected: "
                     + ", ".join(f"'{t}'" for t in top[:10]) + (f" and {len(top) - 10} more" if len(top) > 10 else "") + ".")
    return pd.DataFrame({c: pd.Series([row.get(c) for row in rows], dtype=object) for c in names})


def _read_parquet(path: Path, notes: list[str]) -> pd.DataFrame:
    try:
        # An explicit handle is released even when the file is corrupt (Windows locks open files).
        with path.open("rb") as handle:
            source = pq.ParquetFile(handle)
            meta = source.metadata
            _check_shape(meta.num_rows, meta.num_columns)
            expanded = sum(meta.row_group(i).total_byte_size for i in range(meta.num_row_groups))
            limit = get_settings().max_uncompressed_mb
            if expanded > limit * 1024 * 1024:
                raise TooLarge(f"The file expands to more than {limit} MB, the configured limit.")
            table = source.read()
        # ignore_metadata: never let file-supplied pandas metadata move columns into an index.
        return table.to_pandas(ignore_metadata=True, integer_object_nulls=True)
    except (pa.ArrowException, OSError, ValueError) as exc:
        raise InvalidInput(f"The Parquet file could not be read: {exc}") from exc


def _clean_headers(headers: list, notes: list[str]) -> list[str]:
    result: list[str] = []
    taken = {str(h).strip() for h in headers}
    seen: set[str] = set()
    renamed = []
    for position, original in enumerate(headers, 1):
        name = str(original).strip() if original is not None else ""
        base = name or f"column_{position}"
        candidate, suffix = base, 2
        while candidate in seen or (candidate != name and candidate in taken):
            candidate, suffix = f"{base}_{suffix}", suffix + 1
        if candidate != str(original):
            renamed.append(f"'{original}' → '{candidate}'")
        seen.add(candidate)
        result.append(candidate)
    if renamed:
        notes.append("Blank, padded or repeated headers were renamed: " + ", ".join(renamed[:10])
                     + (f" and {len(renamed) - 10} more" if len(renamed) > 10 else "") + ".")
    return result


def _normalise(frame: pd.DataFrame, notes: list[str], parse_text: bool) -> pd.DataFrame:
    tokens: Counter = Counter()
    columns = {}
    for name in frame.columns:
        columns[name] = _normalise_column(frame[name], name, notes, tokens, parse_text)
    if tokens:
        listed = ", ".join(f"{repr(t) if t else 'empty cell'} × {n:,}" for t, n in tokens.most_common(8))
        notes.append(f"These entries were read as missing values: {listed}.")
    return pd.DataFrame(columns)


def _normalise_column(series: pd.Series, name: str, notes: list[str], tokens: Counter,
                      parse_text: bool) -> pd.Series:
    if pdt.is_bool_dtype(series):
        return series.astype("boolean") if series.hasnans else series.astype(bool)
    if pdt.is_datetime64_any_dtype(series):
        return series
    if pdt.is_numeric_dtype(series) and not pdt.is_complex_dtype(series):
        if pdt.is_unsigned_integer_dtype(series) and len(series) and series.max() > INT64_MAX:
            notes.append(f"'{name}' exceeds the 64-bit integer range and is stored as text.")
            return series.astype(str)
        if pdt.is_float_dtype(series):
            return _finite(series, name, notes)
        return series.astype("Int64") if series.hasnans else series.astype("int64")

    values = series.astype(object).to_numpy(dtype=object, copy=True)
    kinds: Counter = Counter()
    nested = 0
    for i, value in enumerate(values):
        if isinstance(value, (list, dict, tuple, np.ndarray)):
            plain = value.tolist() if isinstance(value, np.ndarray) else value
            values[i] = json.dumps(plain, ensure_ascii=False, default=str)
            kinds["str"] += 1
            nested += 1
        elif value is None or value is pd.NA or value is pd.NaT or value != value:
            values[i] = None
        elif isinstance(value, str):
            if value.strip().casefold() in MISSING_TOKENS:
                tokens[value.strip()] += 1
                values[i] = None
            else:
                kinds["str"] += 1
        elif isinstance(value, bytes):
            values[i] = value.decode("utf-8", errors="backslashreplace")
            kinds["str"] += 1
        elif isinstance(value, (bool, np.bool_)):
            kinds["bool"] += 1
        elif isinstance(value, (int, np.integer)):
            kinds["int" if abs(int(value)) <= INT64_MAX else "bigint"] += 1
        elif isinstance(value, (float, np.floating)):
            kinds["float"] += 1
        else:  # dates, times, decimals
            values[i] = value.isoformat() if hasattr(value, "isoformat") else str(value)
            kinds["str"] += 1
    if nested:
        notes.append(f"'{name}' holds lists or deeply nested values in {counted(nested, 'row')}; they are kept as JSON text.")
    present = set(kinds)
    result = pd.Series(values, index=series.index, dtype=object)
    if not present:
        return result.astype("str")
    if present == {"bool"}:
        return result.astype("boolean") if result.isna().any() else result.astype(bool)
    if present == {"int"}:
        return result.astype("Int64") if result.isna().any() else result.astype("int64")
    if present <= {"int", "float"}:
        return _finite(pd.to_numeric(result).astype("float64"), name, notes)
    if len(present) > 1:
        notes.append(f"'{name}' mixes value types ({', '.join(f'{k}: {n:,}' for k, n in kinds.items())}); "
                     "it is stored as text so every value is preserved.")
    result = result.map(lambda v: None if v is None else str(v)).astype("str")
    return _parse_text_column(result) if parse_text else result


def _finite(series: pd.Series, name: str, notes: list[str]) -> pd.Series:
    infinite = int(np.isinf(series.to_numpy(dtype="float64", na_value=np.nan)).sum())
    if infinite:
        notes.append(f"'{name}' contains {counted(infinite, 'infinite value')}; statistics leave them out.")
    return series.astype("float64")


def _parse_text_column(series: pd.Series) -> pd.Series:
    """Give a CSV column a typed dtype only when every value converts without loss."""
    distinct = series.dropna().unique()
    stripped = [v.strip() for v in distinct]
    has_missing = bool(series.isna().any())
    if all(v.casefold() in ("true", "false") for v in stripped):
        mapping = {v: v.strip().casefold() == "true" for v in distinct}
        return series.map(mapping).astype("boolean" if has_missing else bool)
    if not all(NUMBER.fullmatch(v) and not LEADING_ZERO.match(v) for v in stripped):
        return series
    if all(re.fullmatch(r"[+-]?\d+", v) for v in stripped):
        mapping = {v: int(v) for v in distinct}
        if any(abs(n) > INT64_MAX for n in mapping.values()):
            return series
        return pd.Series([mapping.get(v) if isinstance(v, str) else None for v in series],
                         index=series.index, dtype="Int64" if has_missing else "int64")
    mapping = {v: float(v) for v in distinct}
    if any(np.isinf(n) for n in mapping.values()):
        return series
    return series.map(mapping).astype("float64")
