"""Storage per visitor: unlimited unless a limit is set."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.core.config import get_settings
from app.services.storage_service import dataset_dir
from tests.conftest import SAMPLES

ROWS = b"id,name\n" + b"".join(b"%d,person %d\n" % (i, i * 7919) for i in range(3000)) + b"1,\n"


@pytest.fixture
def limit(monkeypatch):
    return lambda size: monkeypatch.setattr(get_settings(), "max_storage_mb", size / 1024 / 1024)


def usage(api) -> int:
    return api.get("/session/storage")["used"]


def test_usage_is_what_is_on_disk_and_belongs_to_one_visitor(api, other):
    assert api.get("/session/storage") == {"used": 0, "limit": None}
    dataset = api.upload(ROWS)["id"]
    assert usage(api) == sum(p.stat().st_size for p in dataset_dir(dataset).iterdir()) > len(ROWS)
    assert usage(other) == 0
    api.request("DELETE", f"/datasets/{dataset}", 204)
    assert usage(api) == 0


def test_storage_is_unlimited_by_default(api):
    assert get_settings().max_storage_mb == 0
    for _ in range(3):
        api.upload(ROWS)
    assert len(api.get("/datasets")) == 3


def test_full_storage_refuses_uploads_until_something_is_deleted(api, other, limit):
    first = api.upload(ROWS)["id"]
    size = usage(api)
    limit(size + 100)
    detail = api.upload(ROWS, expect=413)["detail"]
    assert "not enough space" in detail and "Delete a dataset" in detail
    api.post("/datasets/samples/synthetic_customers.csv", expect=413)
    assert usage(api) == size and [d["id"] for d in api.get("/datasets")] == [first]
    other.upload(ROWS)  # another visitor's space is separate
    api.request("DELETE", f"/datasets/{first}", 204)
    api.upload(ROWS)


def test_stored_copy_counts_and_leaves_nothing_behind_when_refused(api, limit):
    limit(len(ROWS) + 100)  # the original fits, but not together with the working copy
    api.upload(ROWS, expect=413)
    assert usage(api) == 0 and api.get("/datasets") == []


def test_repair_without_space_stays_pending(api, limit):
    dataset = api.upload(ROWS)["id"]
    size, files = usage(api), sorted(p.name for p in dataset_dir(dataset).iterdir())
    repair = api.post(f"/datasets/{dataset}/repairs", {"action": "drop_missing_rows", "params": {"column": "name"}}, 201)["id"]
    limit(size + 100)
    api.post(f"/repairs/{repair}/approve", {"note": ""}, 413)
    assert usage(api) == size and sorted(p.name for p in dataset_dir(dataset).iterdir()) == files
    assert api.get(f"/datasets/{dataset}")["status"] == "ready"
    limit(size * 3)
    api.post(f"/repairs/{repair}/approve", {"note": ""})
    assert usage(api) > size


def test_model_without_space_is_not_kept(api, limit):
    dataset = api.upload((SAMPLES / "synthetic_pipeline_runs.csv").read_bytes(), "runs.csv")["id"]
    suggested = api.get(f"/pipeline/setup/{dataset}")["suggested"]
    body = {"name": "m", "dataset_id": dataset, "n_estimators": 20, **{k: suggested[k] for k in
            ("target", "failure_value", "time_column", "features")}}
    size = usage(api)
    limit(size + 100)
    api.post("/pipeline/models", body, 413)
    assert usage(api) == size and api.get("/pipeline/models")["models"] == []
    limit(size + 50 * 1024 * 1024)
    model = api.post("/pipeline/models", body, 201)["id"]
    assert usage(api) > size
    api.request("DELETE", f"/pipeline/models/{model}", 204)
    assert usage(api) == size


def test_parallel_uploads_cannot_exceed_the_limit(api, limit):
    dataset = api.upload(ROWS)["id"]
    one = usage(api)
    api.request("DELETE", f"/datasets/{dataset}", 204)
    limit(one * 2 + 100)
    send = lambda _: api.client.post("/api/datasets", headers=api.headers, files={"file": ("d.csv", ROWS)}).status_code
    with ThreadPoolExecutor(5) as pool:
        codes = sorted(pool.map(send, range(5)))
    assert codes == [201, 201, 413, 413, 413] and usage(api) <= one * 2 + 100
