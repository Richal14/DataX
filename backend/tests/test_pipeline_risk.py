import numpy as np
import pandas as pd
import pytest
from sklearn.metrics import f1_score, precision_score, recall_score, roc_auc_score

from app.core.errors import InvalidInput
from app.services.ingestion_service import read_file
from app.services.isolation_forest_service import feature_matrix
from app.services.pipeline_risk_service import score_runs, suggest_setup, train, vote_fraction
from tests.conftest import SAMPLES

FEATURES = ["pipeline_name", "input_rows", "upstream_delay_min", "retry_count", "memory_pct", "schema_changed"]


@pytest.fixture(scope="module")
def runs():
    return read_file(SAMPLES / "synthetic_pipeline_runs.csv", "csv")[0]


@pytest.fixture(scope="module")
def trained(runs):
    return train(runs, "status", "failed", FEATURES, time_column="started_at", n_estimators=100)


def test_setup_suggestion(runs):
    suggested = suggest_setup(runs)["suggested"]
    assert (suggested["target"], suggested["failure_value"], suggested["time_column"]) == ("status", "failed", "started_at")
    assert suggested["features"] == FEATURES
    assert "labelled" not in (suggest_setup(runs)["message"] or "")
    assert suggest_setup(pd.DataFrame({"a": np.arange(50) * 1.5}))["message"]


def test_metrics_match_an_independent_calculation(runs, trained):
    artifact, evaluation = trained
    assert evaluation["split"]["method"] == "chronological"
    test = runs.iloc[1500:]  # already in time order; the latest 25%
    assert (evaluation["train_runs"], evaluation["test_runs"]) == (1500, 500)
    config = artifact["config"]
    risk = vote_fraction(artifact["model"], feature_matrix(test, config["numeric_features"], config["encoded_features"]))
    actual, predicted = (test["status"] == "failed").astype(int), (risk >= 0.5).astype(int)
    assert evaluation["precision"] == pytest.approx(precision_score(actual, predicted), abs=1e-5)
    assert evaluation["recall"] == pytest.approx(recall_score(actual, predicted), abs=1e-5)
    assert evaluation["f1"] == pytest.approx(f1_score(actual, predicted), abs=1e-5)
    assert evaluation["roc_auc"] == pytest.approx(roc_auc_score(actual, risk), abs=1e-5)
    assert evaluation["roc_auc"] > 0.65  # the simulated signal is learnable
    assert sum(evaluation["confusion"].values()) == 500


def test_risk_is_the_fraction_of_tree_votes(runs, trained):
    artifact, _ = trained
    config = artifact["config"]
    x = feature_matrix(runs.head(40), config["numeric_features"], config["encoded_features"])
    risk = vote_fraction(artifact["model"], x)
    prepared = artifact["model"].named_steps["prepare"].transform(x)
    votes = sum(t.predict(prepared) for t in artifact["model"].named_steps["forest"].estimators_)
    assert np.allclose(risk, votes / 100)


def test_order_of_rows_does_not_leak_the_future(runs):
    shuffled = runs.sample(frac=1, random_state=3).reset_index(drop=True)
    _, evaluation = train(shuffled, "status", "failed", FEATURES, time_column="started_at", n_estimators=20)
    assert evaluation["split"]["test_starts_at"] == runs["started_at"].iloc[1500]


def test_leakage_and_random_split_are_flagged(runs):
    leaky = runs.assign(exit_code=(runs["status"] == "failed").astype(int) * 3)
    _, evaluation = train(leaky, "status", "failed", ["exit_code", "memory_pct"], n_estimators=20)
    text = " ".join(evaluation["warnings"])
    assert "exit_code" in text and "split is random" in text


@pytest.mark.parametrize("change", [
    {"failure_value": "nope"}, {"features": ["status"]}, {"features": ["missing"]}, {"features": ["started_at"]}])
def test_invalid_setups(runs, change):
    setup = {"target": "status", "failure_value": "failed", "features": FEATURES, "time_column": "started_at"} | change
    with pytest.raises(InvalidInput):
        train(runs, **setup)


def test_too_little_history_is_refused(runs):
    with pytest.raises(InvalidInput, match="Not enough labelled history"):
        train(runs.head(40), "status", "failed", FEATURES)


def test_scoring_groups_and_required_columns(runs, trained):
    result = score_runs(trained[0], runs, "pipeline_name")
    assert sum(g["runs"] for g in result["groups"]) == 2000 and len(result["groups"]) == 4
    assert sum(b["count"] for b in result["distribution"]) == 2000
    with pytest.raises(InvalidInput, match="lacks columns"):
        score_runs(trained[0], runs.drop(columns="memory_pct"))
    unseen = runs.head(3).assign(pipeline_name="brand_new", input_rows=[1, None, 3])
    assert score_runs(trained[0], unseen)["runs"] == 3
