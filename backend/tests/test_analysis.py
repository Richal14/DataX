"""Statistical results checked against values worked out by hand or by a second method."""
import math

import numpy as np
import pandas as pd
import pytest

from app.core.errors import InvalidInput
from app.services.diagnostics_service import diagnose
from app.services.drift_service import detect_drift, population_stability_index, split_by_time
from app.services.ingestion_service import read_file
from app.services.iqr_service import detect_outliers
from app.services.isolation_forest_service import compare_methods, detect_anomalies
from app.services.profiling_service import profile_dataset
from app.services.quality_service import assess_quality, validate_rules, validate_weights
from app.utils.column_types import category_variants, infer_type, parse_date, parse_number
from tests.conftest import SAMPLES


@pytest.fixture(scope="module")
def customers():
    return read_file(SAMPLES / "synthetic_customers.csv", "csv")[0]


def test_profile_known_values():
    frame = pd.DataFrame({"x": [1.0, 2, 3, 4, np.nan, 1], "c": ["a", "b", "a", "a", "b", "a"]})
    profile = profile_dataset(frame)
    assert (profile["rows"], profile["columns"], profile["missing_cells"], profile["duplicate_rows"]) == (6, 2, 1, 1)
    x = profile["column_profiles"][0]["numeric"]
    assert (x["min"], x["q1"], x["median"], x["q3"], x["max"]) == (1, 1, 2, 3, 4)
    assert x["mean"] == pytest.approx(2.2)
    assert x["std"] == pytest.approx(math.sqrt(6.8 / 4), abs=1e-6)  # sum of squares 6.8, n - 1 = 4
    assert sum(b["count"] for b in x["histogram"]) == 5
    assert profile["column_profiles"][1]["top_values"][0] == {"value": "a", "count": 4, "pct": pytest.approx(66.6667)}


def test_sample_defects_are_counted_exactly(customers, truth):
    expected = truth["customers"]
    profile = profile_dataset(customers)
    columns = {c["name"]: c for c in profile["column_profiles"]}
    assert profile["rows"] == expected["rows"]
    assert profile["duplicate_rows"] == expected["duplicate_rows"]
    assert profile["missing_cells"] == expected["missing_total"]
    unique = customers.drop_duplicates()
    assert infer_type(unique["age"]).invalid_count == expected["non_numeric_ages"]
    assert unique["country"].isin(category_variants(unique["country"])).sum() == expected["country_variants"]
    assert columns["age"]["inferred_type"] == "mixed" and columns["customer_id"]["inferred_type"] == "identifier"


def test_quality_score_by_hand():
    # 4 rows x 2 columns: 1 missing cell of 8, 1 repeated row of 4, 1 non-canonical spelling of 4 text cells.
    frame = pd.DataFrame({"n": [1.0, 1, np.nan, 4], "c": ["red", "red", "Red", "blue"]})
    result = assess_quality(frame, {"completeness": 0.4, "uniqueness": 0.3, "validity": 0.2, "consistency": 0.1})
    scores = {d["name"]: d["score"] for d in result["dimensions"]}
    assert scores == {"completeness": 0.875, "uniqueness": 0.75, "validity": 1, "consistency": 0.75}
    assert result["score"] == pytest.approx(100 * (0.4 * 0.875 + 0.3 * 0.75 + 0.2 + 0.1 * 0.75))
    assert sum(d["contribution"] for d in result["dimensions"]) == pytest.approx(result["score"], abs=0.02)


def test_quality_rules():
    frame = pd.DataFrame({"n": [1, 5, 50], "code": ["AB1", "AB2", "zz"], "k": [1, 1, 2]})
    rules = validate_rules({"n": {"min": 0, "max": 10}, "code": {"pattern": "[A-Z]{2}\\d"}, "k": {"unique": True}}, frame)
    result = assess_quality(frame, rules=rules)
    by_name = {c["column"]: c for c in result["columns"]}
    assert by_name["n"]["invalid"] == 1 and by_name["code"]["invalid"] == 1
    uniqueness = next(d["score"] for d in result["dimensions"] if d["name"] == "uniqueness")
    assert uniqueness == pytest.approx((1 + 2 / 3) / 2, abs=1e-5)


@pytest.mark.parametrize("rules", [{"x": {"min": 1}}, {"c": {"min": 1}}, {"n": {"min": 5, "max": 1}}, {"c": {"pattern": "("}}])
def test_bad_rules_are_refused(rules):
    with pytest.raises(InvalidInput):
        validate_rules(rules, pd.DataFrame({"n": [1], "c": ["a"]}))


@pytest.mark.parametrize("weights", [
    {"completeness": 1}, dict.fromkeys(("completeness", "uniqueness", "validity", "consistency"), 0.3),
    {"completeness": 1.5, "uniqueness": -0.5, "validity": 0, "consistency": 0}])
def test_weights_must_be_complete_and_sum_to_one(weights):
    with pytest.raises(InvalidInput):
        validate_weights(weights)


def test_iqr_by_hand():
    frame = pd.DataFrame({"x": [1, 2, 3, 4, 5, 6, 7, 8, 100], "flat": [1] * 8 + [2]})
    result, mask = detect_outliers(frame)
    x = result["columns"][0]
    assert (x["q1"], x["q3"], x["iqr"], x["lower"], x["upper"]) == (3, 7, 4, -3, 13)
    assert np.flatnonzero(mask).tolist() == [8]
    assert result["records"][0]["_row"] == 9 and "above the upper bound 13" in result["records"][0]["_reasons"][0]["reason"]
    assert result["skipped"][0]["column"] == "flat"
    assert not detect_outliers(frame, k=24)[1].any()  # the upper bound becomes 103


def test_iqr_bounds_are_exclusive_and_ignore_missing():
    frame = pd.DataFrame({"x": [1, 2, 3, 4, 5, 6, 7, 8, 13, None]})
    result, mask = detect_outliers(frame)
    upper = result["columns"][0]["upper"]
    assert result["columns"][0]["count"] == 9
    assert mask.tolist() == [bool(v is not None and v > upper) for v in [1, 2, 3, 4, 5, 6, 7, 8, 13, None]]


def test_isolation_forest_finds_injected_rows_and_is_reproducible(truth):
    frame, _ = read_file(SAMPLES / "synthetic_sensors.parquet", "parquet")
    result, mask, scores = detect_anomalies(frame, contamination=0.04)
    _, again, _ = detect_anomalies(frame, contamination=0.04)
    assert (mask == again).all()
    assert result["flagged_rows"] == pytest.approx(60, abs=2)
    injected = np.isin(np.arange(1, len(frame) + 1), truth["sensors"]["anomalous_rows"])
    assert scores[injected].mean() > scores[~injected].mean()
    assert (mask & injected).sum() / injected.sum() > 0.5  # 4% would be expected by chance
    assert (scores[mask].min() >= scores[~mask].max()) and 0 < scores.min() and scores.max() < 1


def test_isolation_forest_handles_missing_and_categories():
    rng = np.random.default_rng(0)
    frame = pd.DataFrame({"a": rng.normal(size=100), "b": ["x"] * 97 + ["y"] * 2 + [None], "const": 1})
    frame.loc[:4, "a"] = np.nan
    result, _, _ = detect_anomalies(frame, columns=["a", "b", "const"], n_estimators=50)
    assert result["features"] == {"numeric": ["a"], "encoded": ["b"], "dropped_constant": ["const"]}
    assert result["imputed_cells"] == 5
    assert not detect_anomalies(frame.head(5))[0]["available"]
    with pytest.raises(InvalidInput):
        detect_anomalies(frame, contamination=0.9)


def test_method_comparison():
    result = compare_methods(np.array([1, 1, 0, 0], bool), np.array([1, 0, 1, 0], bool))
    assert (result["both"], result["iqr_only"], result["forest_only"], result["neither"]) == (1, 1, 1, 1)
    assert result["agreement"] == pytest.approx(1 / 3, abs=1e-5)


def test_psi_formula():
    # (0.7 - 0.5) ln(0.7 / 0.5) + (0.3 - 0.5) ln(0.3 / 0.5)
    assert population_stability_index([50, 50], [70, 30]) == pytest.approx(0.169460, abs=1e-6)
    assert population_stability_index([5, 5], [50, 50]) == 0


def test_drift_separates_shifted_from_stable_features(truth):
    reference, current = (read_file(SAMPLES / f"synthetic_orders_{p}.json", "json")[0] for p in ("reference", "current"))
    result = detect_drift(reference, current)
    severity = {f["column"]: f["severity"] for f in result["features"]}
    assert all(severity[c] == "high" for c in truth["orders"]["shifted"])
    assert all(severity[c] == "none" for c in truth["orders"]["stable"])
    assert {s["column"] for s in result["skipped"]} == {"order_id", "ordered_at"}
    same = detect_drift(reference, reference)
    assert same["drifted"] == 0 and all(f["psi"] == 0 for f in same["features"])


def test_drift_reports_schema_and_new_categories():
    a = pd.DataFrame({"c": ["x", "y"] * 40, "old": 1})
    b = pd.DataFrame({"c": ["x", "z"] * 40, "new": 1})
    result = detect_drift(a, b)
    assert result["schema_changes"] == {"only_in_reference": ["old"], "only_in_current": ["new"]}
    assert result["features"][0]["new_categories"] == ["z"] and result["features"][0]["lost_categories"] == ["y"]


def test_split_by_time():
    frame = pd.DataFrame({"d": ["2024-01-01", "2024-02-01", "2024-03-01", "03/04/2024"], "v": range(4)})
    before, after, info = split_by_time(frame, "d", "2024-02-01")
    assert before["v"].tolist() == [0] and after["v"].tolist() == [1, 2]
    assert info["excluded_rows"] == 1  # the ambiguous date
    with pytest.raises(InvalidInput):
        split_by_time(frame, "d", "2030-01-01")


def test_value_parsing():
    assert parse_number("$1,234.50") == 1234.5 and parse_number(" 7 ") == 7
    assert parse_number("1.234,5") is None and parse_number("12,34") is None
    assert parse_date("2024-02-30") is None
    assert parse_date("25/12/2024")[1] == "2024-12-25" and parse_date("12/25/2024")[1] == "2024-12-25"
    assert parse_date("03/04/2024") == ("NN/NN/YYYY", None)


def test_diagnostics_are_complete_and_never_offer_outlier_removal(customers):
    result = diagnose(customers)
    kinds = {f["kind"] for f in result["findings"]}
    assert {"duplicates", "missing_values", "type_mismatch", "inconsistent_categories", "inconsistent_format",
            "outliers"} <= kinds
    for finding in result["findings"]:
        assert all(finding[k] for k in ("description", "suggestion", "reason", "impact")) and finding["affected"] > 0
        if finding["kind"] == "outliers":
            assert finding["repairs"] == []
    income = next(f for f in result["findings"] if f["kind"] == "missing_values" and f["column"] == "annual_income")
    assert income["repairs"][0]["action"] == "impute_median"


def test_clean_data_has_no_findings_and_full_score():
    frame = pd.DataFrame({"a": range(1, 11), "b": list("xyxyxyxyxy")})
    assert diagnose(frame)["findings"] == [] and assess_quality(frame)["score"] == 100


def test_numbers_and_counts_read_naturally():
    from app.utils.values import counted, written
    assert [written(v) for v in (1_100_000, 50220.5, 1234567.0, 0.05, -62.13, 0, 100274.25)] == [
        "1,100,000", "50,220.5", "1,234,567", "0.05", "-62.13", "0", "100,274"]
    assert written(0.0000123) == "1.23e-05" and written(61.7716, 4) == "61.77"
    assert [counted(n, "row") for n in (0, 1, 1200)] == ["0 rows", "1 row", "1,200 rows"]


def test_order_key_reads_dates_as_pandas_does():
    from app.utils.column_types import order_key
    dates = ["2024-01-06", "2024-01-06T09:30:15.250", "2024-01-06T09:30:00+05:30", "2024-01-06 23:59:59Z", "31/12/2023"]
    expected = [pd.to_datetime(d, utc=True).timestamp() for d in (*dates[:4], "2023-12-31")]
    assert order_key(pd.Series(dates, dtype="str")).tolist() == expected
    assert order_key(pd.Series(["03/04/2024", "soon"], dtype="str")).isna().all()
