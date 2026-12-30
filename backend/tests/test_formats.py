"""The same table in every supported format must go through the whole product with the same results."""
import hashlib
import io
import json

import openpyxl
import pandas as pd
import pytest
import xlwt

from app.services.ingestion_service import FORMATS

HEADER = ["id", "city", "qty", "price", "zip"]
ROWS = [[i, ["Oslo", "Lima", "Rome"][i % 3], i % 7, 10 + i / 4, f"{i:05d}"] for i in range(1, 41)]
ROWS[3][1] = "oslo "          # inconsistent spelling
ROWS[5][2] = None             # missing
ROWS[9][3] = 9000.5           # outlier
ROWS.append(list(ROWS[20]))   # duplicate


def build(kind: str) -> bytes:
    buffer = io.BytesIO()
    if kind in ("csv", "tsv"):
        separator = "," if kind == "csv" else "\t"
        lines = [HEADER, *([("" if v is None else str(v)) for v in row] for row in ROWS)]
        return "\n".join(separator.join(line) for line in lines).encode()
    if kind == "json":
        return json.dumps([dict(zip(HEADER, row)) for row in ROWS]).encode()
    if kind == "parquet":
        frame = pd.DataFrame(ROWS, columns=HEADER).astype({"qty": "Int64"})
        frame.to_parquet(buffer, index=False)
    elif kind == "xlsx":
        book = openpyxl.Workbook()
        for row in [HEADER, *ROWS]:
            book.active.append(row)
        book.save(buffer)
    else:
        book = xlwt.Workbook()
        sheet = book.add_sheet("Sheet1")
        for r, row in enumerate([HEADER, *ROWS]):
            for c, value in enumerate(row):
                if value is not None:
                    sheet.write(r, c, value)
        book.save(buffer)
    return buffer.getvalue()


def test_limits_list_every_format(server):
    assert server.get("/api/datasets/limits").json()["formats"] == list(FORMATS)


@pytest.mark.parametrize("kind", FORMATS)
def test_whole_workflow(api, kind):
    content = build(kind)
    dataset = api.get(f"/datasets/{api.upload(content, f'Table.{kind.upper()}')['id']}")
    number = dataset["id"]
    assert (dataset["status"], dataset["file_format"], dataset["rows"], dataset["columns"]) == ("ready", kind, 41, 5)
    assert api.get(f"/datasets/{number}/original").content == content
    assert dataset["sha256"] == hashlib.sha256(content).hexdigest()

    profile = api.get(f"/profiling/{number}")["result"]
    assert (profile["missing_cells"], profile["duplicate_rows"]) == (1, 1)
    rows = api.get(f"/datasets/{number}/rows?limit=5")["rows"]
    assert (rows[0]["id"], rows[0]["zip"], rows[0]["price"]) == (1, "00001", 10.25)

    reference = api.get(f"/datasets/{api.upload(build('csv'))['id']}")
    assert dataset["quality_score"] == reference["quality_score"] < 100
    results = [api.get(f"/anomalies/{d}")["result"] for d in (number, reference["id"])]
    assert results[0]["iqr"] == results[1]["iqr"]
    findings = api.get(f"/diagnostics/{number}")["result"]["findings"]
    assert {"Missing values in qty", "Duplicate rows", "Inconsistent spellings in city"} <= {f["title"] for f in findings}

    repair = api.post(f"/datasets/{number}/repairs", {"action": "impute_median", "params": {"column": "qty"}}, 201)
    api.post(f"/repairs/{repair['id']}/approve", {})
    assert api.get(f"/profiling/{number}")["result"]["missing_cells"] == 0
    assert api.get(f"/datasets/{number}/original").content == content  # a repair never touches the upload
    api.post(f"/repairs/{repair['id']}/rollback", {})
    assert api.get(f"/profiling/{number}")["result"]["missing_cells"] == 1
    assert api.get(f"/reports/{number}/download?format=pdf").content.startswith(b"%PDF")


def test_sheet_choice_through_the_api(api):
    book = openpyxl.Workbook()
    book.active.title = "First"
    for row in (["a", "b"], [1, 2]):
        book.active.append(row)
    second = book.create_sheet("Second")
    for row in (["c", "d"], [3, 4], [5, 6]):
        second.append(row)
    buffer = io.BytesIO()
    book.save(buffer)
    content = buffer.getvalue()
    listed = api.request("POST", "/datasets/sheets", files={"file": ("b.xlsx", content)})
    assert [(s["name"], s["default"]) for s in listed] == [("First", True), ("Second", False)]
    assert api.get("/datasets") == []  # listing stores nothing
    dataset = api.upload(content, "b.xlsx", sheet="Second")["id"]
    assert api.get(f"/datasets/{dataset}")["rows"] == 2
    assert api.get(f"/datasets/{dataset}/original").content == content
    api.upload(content, "b.xlsx", expect=422, sheet="Nope")
    api.request("POST", "/datasets/sheets", 422, files={"file": ("b.csv", b"a,b\n1,2\n")})
