import datetime as dt
import io
import zipfile

import openpyxl
import pandas as pd
import pytest
import xlwt

from app.core.errors import InvalidInput, TooLarge, UnsupportedFormat
from app.services import excel_reader
from app.services.ingestion_service import detect_format, read_file


def workbook(*sheets, edit=None) -> bytes:
    book = openpyxl.Workbook()
    book.remove(book.active)
    for title, rows in sheets:
        sheet = book.create_sheet(title)
        for row in rows:
            sheet.append(row)
    if edit:
        edit(book)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def read(tmp_path, content):
    path = tmp_path / "f.xlsx"
    path.write_bytes(content)
    frame, notes = read_file(path, "xlsx")
    path.unlink()  # fails on Windows if the reader kept the file open
    return frame, " ".join(notes)


def test_types_dates_and_missing(tmp_path):
    frame, notes = read(tmp_path, workbook(("S", [
        ["id", "price", "ok", "zip", "day", "at"],
        [1, 1.5, True, "00123", dt.datetime(2024, 1, 2), dt.datetime(2024, 1, 2, 9, 30)],
        [2, None, False, "04567", dt.datetime(2024, 1, 3), dt.datetime(2024, 1, 3)],
        [3, 2, True, "N/A", None, None]])))
    assert [str(t) for t in frame.dtypes] == ["int64", "float64", "bool", "str", "str", "str"]
    assert frame["zip"].tolist()[:2] == ["00123", "04567"]
    assert frame["day"].tolist()[:2] == ["2024-01-02", "2024-01-03"]
    assert frame["at"].tolist()[:2] == ["2024-01-02 09:30:00", "2024-01-03 00:00:00"]
    assert frame.isna().sum().tolist() == [0, 1, 0, 1, 1, 1]
    assert "'N/A' × 1" in notes


def test_same_table_reads_like_its_csv(tmp_path):
    from tests.test_analysis import SAMPLES
    source = SAMPLES / "synthetic_customers.csv"
    from_csv, _ = read_file(source, "csv")
    buffer = io.BytesIO()
    from_csv.to_excel(buffer, index=False)
    frame, _ = read(tmp_path, buffer.getvalue())
    pd.testing.assert_frame_equal(frame, from_csv, check_dtype=False)


def test_titles_blank_rows_and_offset_table(tmp_path):
    frame, notes = read(tmp_path, workbook(("S", [
        ["Sales report"], [], [None, "city", "sales"], [None, "Oslo", 1], [], [None, "Lima", 2]])))
    assert list(frame.columns) == ["city", "sales"] and frame["sales"].tolist() == [1, 2]
    assert "'Sales report'" in notes and "1 completely blank row" in notes


def test_single_column_keeps_its_first_row_as_header(tmp_path):
    frame, _ = read(tmp_path, workbook(("S", [["v"], [1], [2]])))
    assert list(frame.columns) == ["v"] and frame["v"].tolist() == [1, 2]


def test_values_without_a_header_are_kept(tmp_path):
    frame, _ = read(tmp_path, workbook(("S", [["a", "b"], [1, 2], [3, 4, "note"]])))
    assert list(frame.columns) == ["a", "b", "column_3"] and frame["column_3"].iloc[1] == "note"


def test_other_and_hidden_sheets_are_reported(tmp_path):
    def hide(book):
        book["Secret"].sheet_state = "hidden"
    table = [["a", "b"], [1, 2]]
    frame, notes = read(tmp_path, workbook(("Secret", table), ("Cover", [["Welcome"]]), ("Data", table), edit=hide))
    assert len(frame) == 1
    assert "Only the sheet 'Data'" in notes and "'Secret'" in notes and "'Cover'" in notes


def test_formulas_errors_and_merged_cells(tmp_path):
    def merge(book):
        book["S"].merge_cells("A2:A3")
    frame, notes = read(tmp_path, workbook(("S", [
        ["a", "b", "c"], ["x", "=1+1", 1], [None, 5, "#DIV/0!"]]), edit=merge))
    assert "1 formula cell without a saved result" in notes
    assert "#DIV/0! × 1" in notes and "merged cells" in notes
    assert frame["c"].isna().tolist() == [False, True]


def test_saved_formula_results_are_used(tmp_path):
    source = zipfile.ZipFile(io.BytesIO(workbook(("S", [["a", "b"], [1, "=A2*2"]]))))
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w") as out:
        for name in source.namelist():
            data = source.read(name)
            if name.endswith("sheet1.xml"):
                assert b"<v" in data
                data = data.replace(b"<v />", b"<v>2</v>").replace(b"<v></v>", b"<v>2</v>").replace(b"<v/>", b"<v>2</v>")
            out.writestr(name, data)
    frame, notes = read(tmp_path, target.getvalue())
    assert frame["b"].tolist() == [2] and "formula" not in notes


def other_zip() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", "<x/>")
    return buffer.getvalue()


@pytest.mark.parametrize("content, message", [
    (b"", "empty"), (b"a,b\n1,2\n", "not a valid Excel"), (b"\xd0\xcf\x11\xe0" + b"0" * 600, "could not be read"),
    (b"PK\x03\x04junk", "could not be read"), (other_zip(), "could not be read"),
    (workbook(("S", [["a", "b"], [1, 2]]))[:-300], "could not be read"),
    (workbook(("S", [])), "no visible sheet"), (workbook(("S", [["a", "b"]])), "no visible sheet")])
def test_unusable_workbooks_are_explained(tmp_path, content, message):
    with pytest.raises(InvalidInput, match=message):
        read(tmp_path, content)


def test_entity_declarations_are_refused(tmp_path):
    source = zipfile.ZipFile(io.BytesIO(workbook(("S", [["a", "b"], ["x", "y"]]))))
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w") as out:
        for name in source.namelist():
            data = source.read(name)
            if name.endswith("sheet1.xml"):
                assert b">x<" in data
                data = b'<!DOCTYPE x [<!ENTITY e "boom">]>' + data[data.index(b"<worksheet"):].replace(b">x<", b">&e;<")
            out.writestr(name, data)
    with pytest.raises(InvalidInput, match="unsafe XML"):
        read(tmp_path, target.getvalue())


def test_limits(tmp_path, monkeypatch):
    settings = excel_reader.get_settings().model_copy(update={"max_uncompressed_mb": 0})
    content = workbook(("S", [["a", "b"], [1, 2]]))
    monkeypatch.setattr(excel_reader, "get_settings", lambda: settings)
    with pytest.raises(TooLarge, match="expands"):
        read(tmp_path, content)
    settings = settings.model_copy(update={"max_uncompressed_mb": 100, "max_columns": 1})
    with pytest.raises(TooLarge, match="columns"):
        read(tmp_path, content)


def test_macro_workbooks_say_what_to_do():
    assert detect_format("Book.XLSX") == "xlsx" and detect_format("old.XLS") == "xls"
    with pytest.raises(UnsupportedFormat, match="save the file as .xlsx"):
        detect_format("book.xlsm")


def old_workbook(fill) -> bytes:
    book = xlwt.Workbook()
    fill(book)
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def put(sheet, rows, style=None):
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            if value is not None:
                sheet.write(r, c, value, style) if isinstance(value, dt.datetime) else sheet.write(r, c, value)


def test_xls_types_dates_and_merged_cells(tmp_path):
    def fill(book):
        sheet = book.add_sheet("S")
        put(sheet, [["id", "price", "ok", "zip", "day", "team"],
                    [1, 1.5, True, "00123", dt.datetime(2024, 1, 2), None],
                    [2, None, False, "N/A", dt.datetime(2024, 1, 3), None]], xlwt.easyxf(num_format_str="YYYY-MM-DD"))
        sheet.write_merge(1, 2, 5, 5, "A")
    path = tmp_path / "f.xls"
    path.write_bytes(old_workbook(fill))
    frame, notes = read_file(path, "xls")
    assert [str(t) for t in frame.dtypes] == ["int64", "float64", "bool", "str", "str", "str"]
    assert frame["day"].tolist() == ["2024-01-02", "2024-01-03"] and frame["zip"].iloc[0] == "00123"
    assert frame["team"].isna().tolist() == [False, True] and "merged cells" in " ".join(notes)


@pytest.mark.parametrize("kind", ["xlsx", "xls"])
def test_choosing_a_sheet(tmp_path, kind):
    first, second = [["a", "b"], [1, 2]], [["c", "d"], [3, 4], [5, 6]]
    if kind == "xlsx":
        content = workbook(("Cover", [["Hi"]]), ("One", first), ("Two", second))
    else:
        def fill(book):
            for name, rows in (("Cover", [["Hi"]]), ("One", first), ("Two", second)):
                put(book.add_sheet(name), rows)
        content = old_workbook(fill)
    path = tmp_path / f"f.{kind}"
    path.write_bytes(content)
    listed = excel_reader.list_sheets(path)
    assert [(s["name"], s["has_table"], s["default"]) for s in listed] == [
        ("Cover", False, False), ("One", True, True), ("Two", True, False)]
    assert list(read_file(path, kind)[0].columns) == ["a", "b"]
    chosen, notes = read_file(path, kind, sheet="Two")
    assert chosen["c"].tolist() == [3, 5] and "Only the sheet 'Two'" in " ".join(notes)
    with pytest.raises(InvalidInput, match="no sheet named"):
        read_file(path, kind, sheet="Three")
    with pytest.raises(InvalidInput, match="no header with data"):
        read_file(path, kind, sheet="Cover")


def test_wrong_excel_extension_is_read_by_content(tmp_path):
    path = tmp_path / "f.xls"
    path.write_bytes(workbook(("S", [["a", "b"], [1, 2]])))
    assert read_file(path, "xls")[0]["b"].tolist() == [2]
    path.write_bytes(b"<html><table><tr><td>1</td></tr></table></html>")
    with pytest.raises(InvalidInput, match="web pages"):
        read_file(path, "xls")
