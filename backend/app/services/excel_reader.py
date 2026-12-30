"""Reading one table out of an Excel workbook (.xlsx, or the older .xls).

Spreadsheets hold more than a table: several sheets, titles, formulas, merged cells. Whatever is
left out or cannot be read as data is recorded as a note.
"""
import datetime as dt
import os
import re
import zipfile
from collections import Counter
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

import openpyxl
import pandas as pd
import xlrd

from app.core.config import get_settings
from app.core.errors import InvalidInput, TooLarge
from app.utils.values import counted

ZIP_MAGIC = b"PK\x03\x04"
OLE_MAGIC = b"\xd0\xcf\x11\xe0"  # .xls files, and .xlsx files encrypted with a password
HEADER_SEARCH_ROWS = 20
SHEET_FEATURES = re.compile(rb"<(?:\w+:)?(f|mergeCell)[\s/>]")
DTD = b"<!DOCTYPE"  # never present in a genuine workbook, and the way to smuggle in entity attacks
Rows = list[tuple[int, tuple]]


class _Xlsx:
    def __init__(self, handle) -> None:
        self._handle = handle
        self._features = _scan(handle)
        self._book = openpyxl.load_workbook(handle, read_only=True, data_only=True)
        self.sheets = [(s.title, s.sheet_state != "visible") for s in self._book.worksheets]

    def rows(self, title: str) -> Iterator[tuple]:
        sheet = self._book[title]
        sheet.reset_dimensions()  # the stored size is often wrong
        return sheet.iter_rows(values_only=True)

    def describe(self, title: str, rows: Rows, notes: list[str]) -> bool:
        """Note formulas without a saved result. Returns whether the sheet has merged cells."""
        features = self._features.get(self._book[title]._worksheet_path.lstrip("/"), set())
        if "f" in features:
            self._report_unsaved_formulas(title, dict(rows), notes)
        return "mergeCell" in features

    def _report_unsaved_formulas(self, title: str, values: dict[int, tuple], notes: list[str]) -> None:
        """Formulas are read as their last saved result. Some programs save none."""
        unsaved = 0
        book = openpyxl.load_workbook(self._handle, read_only=True, data_only=False)
        try:
            sheet = book[title]
            sheet.reset_dimensions()
            for number, row in enumerate(sheet.iter_rows(), 1):
                known = values.get(number, ())
                for position, cell in enumerate(row):
                    if cell.data_type == "f" and (position >= len(known) or known[position] is None):
                        unsaved += 1
        finally:
            book.close()
        if unsaved:
            notes.append(f"{counted(unsaved, 'formula cell')} without a saved result, read as missing. "
                         "Open the file in Excel, save it and upload it again to include them.")

    def close(self) -> None:
        self._book.close()


class _Xls:
    def __init__(self, handle) -> None:
        content = handle.read()
        self._log = open(os.devnull, "w")  # the library prints warnings about unusual files
        try:
            try:
                self._book = self._open(content, formatting=True)  # needed to know about merged cells
            except (AssertionError, IndexError, KeyError):  # damaged styles do not matter for the values
                self._book = self._open(content, formatting=False)
        except BaseException:
            self._log.close()
            raise
        self.sheets = [(name, self._book.sheet_by_name(name).visibility != 0) for name in self._book.sheet_names()]

    def _open(self, content: bytes, formatting: bool):
        return xlrd.open_workbook(file_contents=content, formatting_info=formatting, ragged_rows=True,
                                  logfile=self._log)

    def rows(self, title: str) -> Iterator[tuple]:
        sheet = self._book.sheet_by_name(title)
        for number in range(sheet.nrows):
            yield tuple(self._value(cell) for cell in sheet.row(number))

    def _value(self, cell):
        if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
            return None
        if cell.ctype == xlrd.XL_CELL_BOOLEAN:
            return bool(cell.value)
        if cell.ctype == xlrd.XL_CELL_ERROR:
            return xlrd.error_text_from_code.get(cell.value, "#VALUE!")
        if cell.ctype == xlrd.XL_CELL_DATE:
            try:
                moment = xlrd.xldate_as_datetime(cell.value, self._book.datemode)
                return moment.time() if 0 <= cell.value < 1 else moment
            except (ValueError, OverflowError):
                return cell.value  # a number formatted as a date that is no real date
        if cell.ctype == xlrd.XL_CELL_NUMBER and cell.value.is_integer():
            return int(cell.value)  # the format stores every number as a float
        return cell.value

    def describe(self, title: str, rows: Rows, notes: list[str]) -> bool:
        return bool(self._book.sheet_by_name(title).merged_cells)

    def close(self) -> None:
        self._book.release_resources()
        self._log.close()


@contextmanager
def _workbook(path: Path):
    """Open by content, because files are often saved under the wrong Excel extension."""
    with path.open("rb") as handle:
        magic = handle.read(4)
        handle.seek(0)
        if not magic:
            raise InvalidInput("The file is empty.")
        if magic != ZIP_MAGIC and magic != OLE_MAGIC and magic[0] != 0x09:  # 0x09 starts the oldest .xls files
            raise InvalidInput("The file is not a valid Excel workbook. Some websites export text or web pages under "
                               "an Excel name. Open it in Excel, save it as .xlsx and upload that.")
        book = None
        try:
            book = (_Xlsx if magic == ZIP_MAGIC else _Xls)(handle)
            yield book
        except (InvalidInput, TooLarge):
            raise
        except Exception as exc:  # a damaged workbook can fail anywhere inside the parser
            if magic == OLE_MAGIC and re.search("encrypted|can't find workbook", str(exc), re.IGNORECASE):
                raise InvalidInput("The workbook is protected with a password. Save a copy without the password "
                                   "and upload that.") from exc
            raise InvalidInput("The Excel workbook could not be read. It may be damaged; "
                               "open it in Excel, save it again and retry.") from exc
        finally:
            if book:
                book.close()


def list_sheets(path: Path) -> list[dict]:
    """Every sheet with what a person needs to choose one. `default` marks the one read without a choice."""
    with _workbook(path) as book:
        sheets = [{"name": title, "hidden": hidden, "has_table": _has_table(book.rows(title))}
                  for title, hidden in book.sheets]
    default = next((s for s in sheets if s["has_table"] and not s["hidden"]), None)
    return [s | {"default": s is default} for s in sheets]


def _has_table(rows: Iterable[tuple]) -> bool:
    filled = 0
    for row in rows:
        filled += any(not _blank(v) for v in row)
        if filled == 2:
            return True
    return False


def read_excel(path: Path, notes: list[str], sheet: str | None = None) -> pd.DataFrame:
    with _workbook(path) as book:
        titles = [title for title, _ in book.sheets]
        if sheet is None:
            title = next((t for t, hidden in book.sheets if not hidden and _has_table(book.rows(t))), None)
            if title is None:
                raise InvalidInput("The workbook has no visible sheet with a header and data rows.")
        elif sheet in titles:
            title = sheet
        else:
            raise InvalidInput(f"The workbook has no sheet named '{sheet[:100]}'.")
        rows = _collect(book.rows(title), title)
        if len(rows) < 2:
            raise InvalidInput(f"The sheet '{title}' has no header with data rows below it.")
        others = [t for t in titles if t != title]
        if others:
            notes.append(f"Only the sheet '{title}' was read. Not imported: "
                         + ", ".join(f"'{t}'" for t in others[:10])
                         + (f" and {len(others) - 10} more" if len(others) > 10 else "") + ".")
        if book.describe(title, rows, notes):
            notes.append("The sheet has merged cells. Excel keeps a merged value only in its first cell, "
                         "so the others are read as missing.")
    return _to_frame(rows, notes)


def _scan(handle) -> dict[str, set[str]]:
    """Refuse unsafe workbooks before parsing, and find per sheet the features the parser does not report."""
    limit = get_settings().max_uncompressed_mb
    features: dict[str, set[str]] = {}
    with zipfile.ZipFile(handle) as archive:
        if sum(item.file_size for item in archive.infolist()) > limit * 1024 * 1024:
            raise TooLarge(f"The file expands to more than {limit} MB, the configured limit.")
        for item in archive.infolist():
            if not item.filename.endswith((".xml", ".rels")):
                continue
            found = features.setdefault(item.filename, set())
            is_sheet = item.filename.startswith("xl/worksheets/")
            tail = b""
            with archive.open(item) as stream:
                while chunk := stream.read(1 << 20):
                    if DTD in tail + chunk:
                        raise InvalidInput("The workbook contains unsafe XML and was not opened.")
                    if is_sheet and len(found) < 2:
                        found.update(m.decode() for m in SHEET_FEATURES.findall(tail + chunk))
                    tail = chunk[-32:]
    return features


def _collect(source: Iterable[tuple], title: str) -> Rows:
    """Rows that hold a value, with their Excel row numbers and without trailing empty cells."""
    limit = get_settings().max_rows
    rows = []
    for number, row in enumerate(source, 1):
        end = len(row)
        while end and _blank(row[end - 1]):
            end -= 1
        if end:
            rows.append((number, row[:end]))
            if len(rows) > limit + HEADER_SEARCH_ROWS:
                raise TooLarge(f"The sheet '{title}' has more than {limit:,} rows, the configured limit.")
    return rows


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _header_position(rows: Rows) -> int:
    """Titles above a table usually fill one cell, so the header is the first row that fills several."""
    filled = [sum(not _blank(v) for v in row) for _, row in rows[:HEADER_SEARCH_ROWS]]
    return next((i for i, count in enumerate(filled[:-1]) if count > 1), 0)


def _to_frame(numbered: Rows, notes: list[str]) -> pd.DataFrame:
    start = _header_position(numbered)
    if start:
        skipped = [str(next(v for v in row if not _blank(v)))[:60] for _, row in numbered[:start]]
        notes.append(f"{counted(start, 'row')} above the table read as titles, not data: "
                     + ", ".join(f"'{s}'" for s in skipped[:5]) + ".")
    header_number, header = numbered[start]
    body = numbered[start + 1:]
    blank = body[-1][0] - header_number - len(body)
    if blank:
        notes.append(f"{counted(blank, 'completely blank row')} inside the table skipped.")

    used = {i for i, value in enumerate(header) if not _blank(value)}
    for _, row in body:
        if len(row) > len(used) or any(i not in used for i in range(len(row))):
            used.update(i for i, value in enumerate(row) if not _blank(value))
    limit = get_settings().max_columns
    if len(used) > limit:
        raise TooLarge(f"The file has {len(used):,} columns; the configured limit is {limit:,}.")

    errors: Counter = Counter()
    positions = sorted(used)
    columns = [_column([row[i] if i < len(row) else None for _, row in body], errors) for i in positions]
    if errors:
        notes.append("Excel errors were read as missing values: "
                     + ", ".join(f"{e} × {n:,}" for e, n in errors.most_common(8)) + ".")
    frame = pd.concat(columns, axis=1)
    frame.columns = ["" if i >= len(header) or _blank(header[i]) else _label(header[i]) for i in positions]
    return frame


EXCEL_ERRORS = {"#DIV/0!", "#VALUE!", "#REF!", "#NAME?", "#NUM!", "#NULL!", "#N/A", "#SPILL!", "#CALC!"}


def _column(values: list, errors: Counter) -> pd.Series:
    dates = others = 0
    for i, value in enumerate(values):
        if isinstance(value, str) and value in EXCEL_ERRORS:
            errors[value] += 1
            values[i] = None
        elif isinstance(value, dt.datetime):
            dates += 1
        elif value is not None:
            others += 1
    if dates:
        # Excel has no separate date type: a date is a timestamp at midnight.
        whole_days = all(v.time() == dt.time() for v in values if isinstance(v, dt.datetime))
        if whole_days or others:
            values = [_label(v) if isinstance(v, dt.datetime) else v for v in values]
        else:
            values = [v.isoformat(sep=" ", timespec="seconds") if v is not None else None for v in values]
    return pd.Series(values, dtype=object)


def _label(value):
    if isinstance(value, dt.datetime):
        return value.date().isoformat() if value.time() == dt.time() else value.isoformat(sep=" ", timespec="seconds")
    return value
