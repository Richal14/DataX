import hashlib
import io

import pandas as pd
import pytest

from tests.conftest import SAMPLES, Api

CSV = b"id,qty,color\n1,5,red\n2,,Red\n3,7,red\n3,7,red\n4,9,blue\n"


def test_health_and_auth_required(server):
    assert server.get("/api/health").json() == {"status": "ok"}
    open_routes = {("get", "/api/health"), ("post", "/api/session"), ("get", "/api/datasets/limits")}
    checked = 0
    for path, operations in server.get("/api/openapi.json").json()["paths"].items():
        for method in operations:
            if (method, path) not in open_routes:
                url = path
                for name in ("dataset_id", "repair_id", "model_id", "graph_id", "run_id", "name"):
                    url = url.replace(f"{{{name}}}", "1")
                assert server.request(method, url).status_code == 401, (method, path)
                checked += 1
    assert checked > 30


def test_upload_runs_full_analysis(api):
    created = api.upload(CSV, name="Colours")
    dataset = api.get(f"/datasets/{created['id']}")
    assert (dataset["status"], dataset["rows"], dataset["columns"], dataset["file_size"]) == ("ready", 5, 3, len(CSV))
    assert dataset["sha256"] == hashlib.sha256(CSV).hexdigest()
    profile = api.get(f"/profiling/{dataset['id']}")["result"]
    assert (profile["missing_cells"], profile["duplicate_rows"]) == (1, 1)
    assert api.get(f"/quality/{dataset['id']}")["result"]["score"] == dataset["quality_score"]
    assert api.get(f"/datasets/{dataset['id']}/original").content == CSV
    assert api.get(f"/datasets/{dataset['id']}/duplicates")["rows"][0]["_first"] == 3
    assert api.get(f"/datasets/{dataset['id']}/rows?only=missing")["total"] == 1


@pytest.mark.parametrize("name", ["synthetic_customers.csv", "synthetic_orders_current.json", "synthetic_sensors.parquet"])
def test_all_formats_and_downloads(api, name):
    dataset = api.post(f"/datasets/samples/{name}", expect=201)
    assert dataset["is_synthetic"] and api.get(f"/datasets/{dataset['id']}")["status"] == "ready"
    frames = [pd.read_csv(io.BytesIO(api.get(f"/datasets/{dataset['id']}/download?format=csv").content)),
              pd.DataFrame(api.get(f"/datasets/{dataset['id']}/download?format=json")),
              pd.read_parquet(io.BytesIO(api.get(f"/datasets/{dataset['id']}/download?format=parquet").content))]
    assert {f.shape for f in frames} == {(dataset["rows"], dataset["columns"])}


@pytest.mark.parametrize(("content", "filename", "status"), [
    (b"x", "a.xls", 422), (b"x", "a.xlsm", 415), (b"a\tb\n1\t2\t3\n", "a.tsv", 422), (b"x", "a.xlsx", 422), (b"", "a.csv", 422), (b"a,b\n1,2,3\n", "a.csv", 422), (b"junk", "a.parquet", 422),
    (b"a\n" + b"1\n" * 1_200_000, "big.csv", 413)])
def test_bad_uploads_leave_nothing_behind(api, content, filename, status):
    assert api.upload(content, filename, expect=status)["detail"]
    assert api.get("/datasets") == []


def test_file_name_cannot_escape_storage(api):
    assert api.upload(CSV, "../../evil.csv")["original_filename"] == "evil.csv"


def test_users_are_isolated(api, other):
    mine = api.upload(CSV)["id"]
    repair = api.post(f"/datasets/{mine}/repairs", {"action": "remove_duplicates"}, 201)["id"]
    for path in (f"/datasets/{mine}", f"/datasets/{mine}/rows", f"/datasets/{mine}/download", f"/datasets/{mine}/original",
                 f"/profiling/{mine}", f"/quality/{mine}", f"/anomalies/{mine}", f"/diagnostics/{mine}",
                 f"/reports/{mine}", f"/repairs/{repair}", f"/pipeline/setup/{mine}"):
        other.get(path, 404)
    other.post(f"/repairs/{repair}/approve", {}, 404)
    other.request("DELETE", f"/datasets/{mine}", 404)
    theirs = other.upload(CSV)["id"]
    other.post("/drift", {"current_dataset_id": theirs, "reference_dataset_id": mine}, 404)
    assert [d["id"] for d in other.get("/datasets")] == [theirs]
    assert all(a["dataset_id"] != mine for a in other.get("/audit"))


def test_quality_weights_rules_and_history(api):
    dataset = api.upload(CSV)["id"]
    weights = {"completeness": 1, "uniqueness": 0, "validity": 0, "consistency": 0}
    result = api.post(f"/quality/{dataset}", {"weights": weights, "rules": {"qty": {"max": 8}}})["result"]
    assert result["score"] == pytest.approx(100 * 14 / 15, abs=0.01)
    assert len(api.get(f"/quality/{dataset}/history")) == 2
    findings = api.get(f"/diagnostics/{dataset}")["result"]["findings"]
    assert any(f["kind"] == "rule_violation" and f["column"] == "qty" for f in findings)
    api.post(f"/quality/{dataset}", {"weights": weights | {"validity": 0.5}}, 422)


def test_repair_approval_rollback_and_audit(api):
    dataset = api.upload(CSV)["id"]
    before = api.get(f"/datasets/{dataset}/rows")
    repair = api.post(f"/datasets/{dataset}/repairs", {"action": "impute_median", "params": {"column": "qty"}}, 201)
    assert repair["preview"]["changes"] == [{"row": 2, "column": "qty", "before": None, "after": 7}]
    assert api.get(f"/datasets/{dataset}/rows") == before  # a proposal changes nothing

    approved = api.post(f"/repairs/{repair['id']}/approve", {"note": "checked"})
    assert approved["status"] == "approved" and approved["can_roll_back"] and approved["decided_at"]
    after = api.get(f"/datasets/{dataset}/rows")
    assert after["rows"][1]["qty"] == 7
    assert [r for i, r in enumerate(after["rows"]) if i != 1] == [r for i, r in enumerate(before["rows"]) if i != 1]
    assert api.get(f"/profiling/{dataset}")["result"]["missing_cells"] == 0
    assert api.get(f"/datasets/{dataset}/original").content == CSV
    api.post(f"/repairs/{repair['id']}/approve", {}, 409)
    api.post(f"/repairs/{repair['id']}/reject", {}, 409)

    assert api.post(f"/repairs/{repair['id']}/rollback")["status"] == "rolled_back"
    assert api.get(f"/datasets/{dataset}/rows") == before
    assert api.get(f"/datasets/{dataset}")["status"] == "ready"
    api.post(f"/repairs/{repair['id']}/rollback", expect=409)
    assert len(api.get(f"/datasets/{dataset}/versions")) == 2  # the repaired version is retained
    actions = [a["action"] for a in api.get(f"/audit?dataset_id={dataset}")]
    assert actions == ["repair.rolled_back", "repair.approved", "repair.proposed", "dataset.uploaded"]


def test_stale_rejected_and_out_of_order_repairs(api):
    dataset = api.upload(CSV)["id"]
    propose = lambda action, **params: api.post(f"/datasets/{dataset}/repairs", {"action": action, "params": params}, 201)["id"]  # noqa: E731
    first, stale, rejected = propose("impute_median", column="qty"), propose("remove_duplicates"), propose("remove_duplicates")
    assert api.post(f"/repairs/{rejected}/reject", {"note": "no"})["status"] == "rejected"
    api.post(f"/repairs/{first}/approve", {})
    api.post(f"/repairs/{stale}/approve", {}, 409)
    assert api.get(f"/repairs/{stale}")["status"] == "pending" and api.get(f"/repairs/{stale}")["is_stale"]
    second = propose("standardize_categories", column="color")
    api.post(f"/repairs/{second}/approve", {})
    api.post(f"/repairs/{first}/rollback", expect=409)
    api.post(f"/repairs/{second}/rollback")
    api.post(f"/repairs/{first}/rollback")
    assert api.get(f"/datasets/{dataset}")["version"] == 1
    api.post(f"/datasets/{dataset}/repairs", {"action": "impute_mode", "params": {"column": "id"}}, 409)  # no effect


def test_anomaly_run_and_export(api):
    dataset = api.post("/datasets/samples/synthetic_sensors.parquet", expect=201)["id"]
    result = api.post(f"/anomalies/{dataset}", {"k": 2, "contamination": 0.1, "n_estimators": 50})["result"]
    assert result["isolation_forest"]["flagged_rows"] == 150 and result["iqr"]["k"] == 2
    table = pd.read_csv(io.BytesIO(api.get(f"/anomalies/{dataset}/flags.csv").content))
    assert table["datax_forest_flag"].sum() == 150 and table["datax_iqr_flag"].sum() == result["iqr"]["flagged_rows"]
    api.post(f"/anomalies/{dataset}", {"contamination": 0.9}, 422)
    api.post(f"/anomalies/{dataset}", {"forest_columns": ["nope"]}, 422)


def test_drift_between_datasets_and_over_time(api):
    reference = api.post("/datasets/samples/synthetic_orders_reference.json", expect=201)["id"]
    current = api.post("/datasets/samples/synthetic_orders_current.json", expect=201)["id"]
    run = api.post("/drift", {"current_dataset_id": current, "reference_dataset_id": reference})
    assert run["result"]["drifted"] == 2 and api.get(f"/drift/{run['id']}") == run
    split = api.post("/drift", {"current_dataset_id": current, "time_column": "ordered_at"})["result"]
    assert split["reference_rows"] + split["current_rows"] == 900 and split["drifted"] == 0
    api.post("/drift", {"current_dataset_id": current}, 422)
    api.post("/drift", {"current_dataset_id": current, "reference_dataset_id": current}, 422)


def test_risk_model_graph_and_dashboard(api):
    assert api.get("/pipeline/models")["message"]
    assert all(v in (None, 0) for v in api.get("/dashboard")["totals"].values())
    dataset = api.post("/datasets/samples/synthetic_pipeline_runs.csv", expect=201)["id"]
    suggested = api.get(f"/pipeline/setup/{dataset}")["suggested"]
    model = api.post("/pipeline/models", {"dataset_id": dataset, "name": "M", "n_estimators": 30, **suggested}, 201)
    assert model["is_synthetic"]
    scored = api.post(f"/pipeline/models/{model['id']}/score", {"dataset_id": dataset, "group_column": "pipeline_name"})["result"]
    assert scored["includes_training_data"] and api.get("/dashboard")["totals"]["pipeline_risks"] == scored["elevated"]
    one = api.post(f"/pipeline/models/{model['id']}/score-one", {"values": {"memory_pct": 95, "retry_count": 4, "pipeline_name": "new"}})
    assert 0 <= one["risk"] <= 1 and one["unseen_values"] == ["pipeline_name"]

    node = lambda i, **extra: {"id": i, "kind": "source", "label": i, "x": 0, "y": 0, **extra}  # noqa: E731
    graph = {"name": "G", "nodes": [node("a", pipeline="orders_ingest"), node("b", dataset_id=dataset), node("c", pipeline="ghost")],
             "edges": [{"source": "a", "target": "b"}],
             "history": {"dataset_id": dataset, "pipeline_column": "pipeline_name", "status_column": "status",
                         "failure_value": "failed", "time_column": "started_at", "model_id": model["id"]}}
    saved = api.post("/pipeline/graphs", graph, 201)
    status = api.get(f"/pipeline/graphs/{saved['id']}/status")["nodes"]
    frame = pd.read_csv(SAMPLES / "synthetic_pipeline_runs.csv").query("pipeline_name == 'orders_ingest'")
    assert status["a"]["runs"]["failures"] == (frame["status"] == "failed").sum()
    assert status["a"]["runs"]["last_status"] == frame["status"].iloc[-1] and status["a"]["runs"]["latest_risk"] is not None
    assert status["c"]["runs"] is None and status["b"]["dataset"]["score"] > 0
    cycle = graph | {"edges": [{"source": "a", "target": "b"}, {"source": "b", "target": "a"}]}
    api.request("PUT", f"/pipeline/graphs/{saved['id']}", 422, json=cycle)
    api.request("DELETE", f"/pipeline/models/{model['id']}", 204)
    assert api.get("/dashboard")["totals"]["pipeline_risks"] is None
    assert api.get(f"/pipeline/graphs/{saved['id']}/status")["warnings"]


def test_dashboard_history_holds_only_analysed_versions(api):
    dataset = api.upload(CSV)["id"]
    listed = api.get(f"/datasets/{dataset}")
    assert listed["analysed_at"] >= listed["created_at"]
    entry = api.get("/dashboard")["datasets"][0]
    assert [p["version"] for p in entry["history"]] == [1]
    assert {k: entry[k] for k in ("missing_cells", "duplicate_rows", "anomalous_rows")} == {
        k: v for k, v in entry["history"][0].items() if k != "version"}
    column = api.get(f"/profiling/{dataset}")["result"]["column_profiles"][0]["name"]
    repair = api.post(f"/datasets/{dataset}/repairs", {"action": "drop_column", "params": {"column": column}}, 201)
    api.post(f"/repairs/{repair['id']}/approve", {"note": ""})
    entry = api.get("/dashboard")["datasets"][0]
    assert [p["version"] for p in entry["history"]] == [1, 2] and entry["history"][-1]["missing_cells"] == entry["missing_cells"]


def test_reports(api):
    dataset = api.upload(b'name,v\n"=HYPERLINK(1)",1\n<b>x</b>,2\n\xe6\x97\xa5\xe6\x9c\xac,\n')["id"]
    titles = [s["title"] for s in api.get(f"/reports/{dataset}")["sections"]]
    assert len(titles) == 11
    assert api.get(f"/reports/{dataset}/download?format=pdf").content.startswith(b"%PDF")
    text = api.get(f"/reports/{dataset}/download?format=csv").content.decode("utf-8-sig")
    assert all(t in text for t in titles) and ",=HYPERLINK" not in text


def test_delete_dataset(api):
    dataset = api.upload(CSV)["id"]
    api.request("DELETE", f"/datasets/{dataset}", 204)
    api.get(f"/datasets/{dataset}", 404)
    assert api.get("/audit")[0]["action"] == "dataset.deleted"


def test_settings(api):
    preferences = api.get("/session")["preferences"] | {"iqr_k": 3}
    assert api.request("PATCH", "/session", json={"preferences": preferences})["preferences"]["iqr_k"] == 3
    dataset = api.upload(CSV)["id"]
    assert api.get(f"/anomalies/{dataset}")["result"]["iqr"]["k"] == 3
    api.request("PATCH", "/session", 422, json={"preferences": preferences | {"iqr_k": -1}})
