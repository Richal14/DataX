import pandas as pd
import pytest

from app.core.errors import InvalidInput
from app.services.quality_service import DEFAULT_WEIGHTS
from app.services.repair_service import apply_repair, build_preview


@pytest.fixture
def frame():
    return pd.DataFrame({
        "n": pd.array([1, None, 4, 1, 10], "Int64"),
        "c": ["Red", "red", "Red", "Red", None],
        "m": ["1", "2,000", "x", "1", "5"],
        "d": ["2024-01-05", "7 Jan 2024", "03/04/2024", "2024-01-05", None],
        "self": [1, 2, 3, 1, 5],  # a name that collides with keyword arguments
    })


def test_median_changes_only_missing_cells(frame):
    original = frame.copy(deep=True)
    after = apply_repair(frame, "impute_median", {"column": "n"})
    assert after["n"].tolist() == [1, 2.5, 4, 1, 10]
    pd.testing.assert_frame_equal(after.drop(columns="n"), frame.drop(columns="n"))
    pd.testing.assert_frame_equal(frame, original)  # the input is never modified


def test_mode_constant_and_drops(frame):
    assert apply_repair(frame, "impute_mode", {"column": "c"})["c"].iloc[4] == "Red"
    assert apply_repair(frame, "impute_constant", {"column": "c", "value": "Unknown"})["c"].iloc[4] == "Unknown"
    assert apply_repair(frame, "drop_missing_rows", {"column": "n"}).index.tolist() == [0, 2, 3, 4]
    assert "c" not in apply_repair(frame, "drop_column", {"column": "c"})
    with pytest.raises(InvalidInput):
        apply_repair(frame, "impute_constant", {"column": "n", "value": "abc"})


def test_duplicates_all_or_selected(frame):
    assert apply_repair(frame, "remove_duplicates", {}).index.tolist() == [0, 1, 2, 4]
    assert apply_repair(frame, "remove_duplicates", {"rows": [4]}).index.tolist() == [0, 1, 2, 4]
    with pytest.raises(InvalidInput):
        apply_repair(frame, "remove_duplicates", {"rows": [1]})  # the first occurrence is protected


def test_numeric_conversion_keeps_or_clears_failures(frame):
    kept = apply_repair(frame, "convert_type", {"column": "m", "target": "numeric", "on_error": "keep"})
    assert kept["m"].tolist() == ["1", "2000", "x", "1", "5"]
    cleared = apply_repair(frame, "convert_type", {"column": "m", "target": "numeric", "on_error": "null"})
    assert str(cleared["m"].dtype) == "Int64" and cleared["m"].isna().tolist() == [False, False, True, False, False]


@pytest.mark.parametrize("on_error", ["keep", "null"])
def test_ambiguous_dates_are_never_guessed_or_dropped(frame, on_error):
    after = apply_repair(frame, "convert_type", {"column": "d", "target": "datetime", "on_error": on_error})
    assert after["d"].tolist()[:4] == ["2024-01-05", "2024-01-07", "03/04/2024", "2024-01-05"]


def test_category_standardisation(frame):
    assert apply_repair(frame, "standardize_categories", {"column": "c"})["c"].tolist()[:4] == ["Red"] * 4


def test_columns_with_awkward_names(frame):
    frame["self"] = pd.array([1, None, 3, 1, 5], "Int64")
    assert apply_repair(frame, "impute_median", {"column": "self"})["self"].iloc[1] == 2


def test_preview_lists_exact_changes(frame):
    after = apply_repair(frame, "impute_median", {"column": "n"})
    preview = build_preview(frame, after, DEFAULT_WEIGHTS, {})
    assert preview["changed_cells"] == 1
    assert preview["changes"] == [{"row": 2, "column": "n", "before": None, "after": 2.5}]
    assert preview["quality_after"] > preview["quality_before"]


def test_unknown_actions_and_columns(frame):
    for action, params in (("explode", {}), ("impute_median", {"column": "nope"}), ("impute_median", {"column": "c"})):
        with pytest.raises(InvalidInput):
            apply_repair(frame, action, params)
