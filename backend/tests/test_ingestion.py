import io
import json

import numpy as np
import pandas as pd
import pytest

from app.core.errors import InvalidInput, UnsupportedFormat
from app.services.ingestion_service import detect_format, read_file


def read(tmp_path, content, suffix):
    path = tmp_path / f"f.{suffix}"
    path.write_bytes(content if isinstance(content, bytes) else content.encode())
    return read_file(path, suffix)


def test_csv_types_and_missing_tokens(tmp_path):
    frame, notes = read(tmp_path, "id,qty,price,ok,zip\n1,5,1.5,true,00123\n2,NA,2,false,04567\n3,7,,TRUE,10000\n", "csv")
    assert [str(t) for t in frame.dtypes] == ["int64", "Int64", "float64", "bool", "str"]
    assert frame["zip"].tolist() == ["00123", "04567", "10000"]  # leading zeros survive
    assert frame["qty"].isna().tolist() == [False, True, False]
    assert any("'NA' × 1" in n for n in notes)


def test_csv_large_integers_are_exact(tmp_path):
    frame, _ = read(tmp_path, "a,b\n9007199254740993,1\n,2\n", "csv")
    assert frame["a"].iloc[0] == 9007199254740993
    frame, _ = read(tmp_path, "a,b\n99999999999999999999,1\n", "csv")
    assert frame["a"].iloc[0] == "99999999999999999999"


def test_csv_row_with_extra_fields_is_refused_with_its_line(tmp_path):
    with pytest.raises(InvalidInput, match="Line 3 has 3 fields"):
        read(tmp_path, "a,b\n1,2\n1,2,3\n", "csv")


def test_csv_short_rows_blank_lines_and_headers_are_reported(tmp_path):
    frame, notes = read(tmp_path, "a,a,\n1,2,3\n\n4\n", "csv")
    assert list(frame.columns) == ["a", "a_2", "column_3"]
    assert len(frame) == 2
    text = " ".join(notes)
    assert "1 completely blank" in text and "1 row had fewer" in text and "renamed" in text


@pytest.mark.parametrize("delimiter", [";", "\t", "|"])
def test_csv_delimiters_and_quotes(tmp_path, delimiter):
    frame, _ = read(tmp_path, f'x{delimiter}y\n"a{delimiter}b"{delimiter}1\n"line\nbreak"{delimiter}2\n', "csv")
    assert frame["x"].tolist() == [f"a{delimiter}b", "line\nbreak"]
    assert frame["y"].tolist() == [1, 2]


def test_csv_encodings(tmp_path):
    frame, notes = read(tmp_path, "name\ncafé\n".encode("cp1252"), "csv")
    assert frame["name"].tolist() == ["café"] and "UTF-8" in notes[0]
    frame, _ = read(tmp_path, "name\ncafé\n".encode("utf-8-sig"), "csv")
    assert list(frame.columns) == ["name"]


def test_json_shapes(tmp_path):
    records = [{"a": 1, "b": "x"}, {"a": 2, "c": {"k": [1], "m": {"n": 5}}}]
    frame, notes = read(tmp_path, json.dumps(records), "json")
    assert list(frame.columns) == ["a", "b", "c.k", "c.m.n"]
    assert frame["c.k"].iloc[1] == "[1]" and frame["c.m.n"].iloc[1] == 5
    assert any("spread into columns" in n for n in notes) and any("JSON text" in n for n in notes)
    lines, _ = read(tmp_path, "\n".join(json.dumps(r) for r in records), "json")
    pd.testing.assert_frame_equal(frame, lines)
    columns, _ = read(tmp_path, '{"a": [1, 2], "b": ["x", null]}', "json")
    assert columns["a"].tolist() == [1, 2] and columns["b"].isna().tolist() == [False, True]


def test_json_mixed_types_are_preserved_as_text(tmp_path):
    frame, notes = read(tmp_path, '[{"a": 1}, {"a": "two"}, {"a": true}]', "json")
    assert frame["a"].tolist() == ["1", "two", "True"] and any("mixes value types" in n for n in notes)


def test_parquet_round_trip(tmp_path):
    source = pd.DataFrame({"n": pd.array([1, None, 3], "Int64"), "t": pd.to_datetime(["2024-01-01", None, "2024-01-03"]),
                           "s": ["a", None, "c"], "f": [1.5, np.nan, 2.5]})
    buffer = io.BytesIO()
    source.to_parquet(buffer)
    frame, _ = read(tmp_path, buffer.getvalue(), "parquet")
    assert frame["n"].tolist()[0] == 1 and str(frame["n"].dtype) == "Int64"
    assert frame.isna().sum().tolist() == [1, 1, 1, 1]


@pytest.mark.parametrize(("content", "suffix"), [
    ("", "csv"), ("a,b\n", "csv"), (b"a\x00b\n1\n", "csv"), ("[1, 2]", "json"), ("{broken", "json"), ("[]", "json"),
    (b"not parquet", "parquet")])
def test_unusable_files_are_refused(tmp_path, content, suffix):
    with pytest.raises(InvalidInput):
        read(tmp_path, content, suffix)


def test_format_detection():
    assert detect_format("X.CSV") == "csv"
    with pytest.raises(UnsupportedFormat):
        detect_format("x.docx")


def test_json_flattening_loses_nothing(tmp_path):
    frame, _ = read(tmp_path, json.dumps([{"a.b": 1, "a": {"b": 2}, "e": {}}, {"a.b": 3, "a": None, "e": None}]), "json")
    assert list(frame.columns) == ["a.b", "a.b_2", "e"]  # an all-empty parent column is not added
    assert frame["a.b"].tolist() == [1, 3] and frame["a.b_2"].iloc[0] == 2 and frame["e"].iloc[0] == "{}"
    mixed, _ = read(tmp_path, '[{"a": {"b": 1}}, {"a": "text"}]', "json")
    assert mixed["a"].iloc[1] == "text" and mixed["a.b"].iloc[0] == 1
    deep, _ = read(tmp_path, '[{"a": {"b": {"c": {"d": {"e": {"f": 1}}}}}}]', "json")
    assert deep["a.b.c.d.e"].iloc[0] == '{"f": 1}'


def test_json_tables_inside_objects(tmp_path):
    frame, notes = read(tmp_path, '{"ok": true, "data": {"page": 1, "items": [{"x": 1}, {"x": 2}]}}', "json")
    assert frame["x"].tolist() == [1, 2] and "'data.items'" in notes[0] and "ok, page" in notes[0]
    source = pd.DataFrame({"x": [1, 2], "y": ["a", None]})
    for text in (source.to_json(), source.to_json(orient="records"), source.to_json(orient="records", lines=True)):
        frame, _ = read(tmp_path, text, "json")
        assert frame["x"].tolist() == [1, 2] and frame["y"].isna().tolist() == [False, True]


def test_tsv(tmp_path):
    frame, notes = read(tmp_path, "id\ttext\tzip\n1\ta, b\t00123\n2\tNA\t04567\n", "tsv")
    assert frame["text"].iloc[0] == "a, b" and frame["zip"].tolist() == ["00123", "04567"]
    assert frame["id"].tolist() == [1, 2] and not any("delimiter" in n for n in notes)
    with pytest.raises(InvalidInput, match="Line 3 has 3 fields"):
        read(tmp_path, "a\tb\n1\t2\n1\t2\t3\n", "tsv")
    frame, notes = read(tmp_path, "a,b\n1,2\n", "tsv")  # a comma file saved under the wrong name
    assert list(frame.columns) == ["a", "b"] and "','" in notes[0]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "utf-32", "cp1252"])
@pytest.mark.parametrize("suffix", ["csv", "tsv", "json"])
def test_text_encodings(tmp_path, encoding, suffix):
    text = {"csv": "name,n\ncafé,1\nplain,2\n", "tsv": "name\tn\ncafé\t1\nplain\t2\n",
            "json": '[{"name": "café", "n": 1}, {"name": "plain", "n": 2}]'}[suffix]
    frame, _ = read(tmp_path, text.encode(encoding), suffix)
    assert list(frame.columns) == ["name", "n"] and frame["name"].tolist() == ["café", "plain"]


def test_unclosed_quote_is_refused_with_its_line(tmp_path):
    with pytest.raises(InvalidInput, match="near line 3"):
        read(tmp_path, 'a,b\n1,x\n2,"y\n3,z\n4,w\n', "csv")
    frame, _ = read(tmp_path, 'size,n\n5" pipe,1\n"two\nlines",2\n', "csv")  # neither of these is a mistake
    assert frame["size"].tolist() == ['5" pipe', "two\nlines"]


def test_sheet_choice_needs_excel(tmp_path):
    path = tmp_path / "f.csv"
    path.write_text("a,b\n1,2\n")
    with pytest.raises(InvalidInput, match="Only Excel"):
        read_file(path, "csv", sheet="S")
