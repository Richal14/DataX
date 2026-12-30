import os
import tempfile
from pathlib import Path

# Must be set before the application is imported: tests never touch real storage.
_storage = tempfile.TemporaryDirectory(prefix="datax-tests-", ignore_cleanup_errors=True)
os.environ.update({"DATAX_STORAGE_DIR": _storage.name, "DATAX_DATABASE_URL": "", "DATAX_MAX_UPLOAD_MB": "2",
                   "DATAX_SECRET_KEY": "test-secret-that-is-long-enough-for-hs256",
                   "DATAX_ENVIRONMENT": "test"})

import json  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.core.security import new_sessions  # noqa: E402
from app.main import app  # noqa: E402

SAMPLES = Path(__file__).resolve().parents[1] / "sample_data"


@pytest.fixture(scope="session")
def truth() -> dict:
    return json.loads((SAMPLES / "ground_truth.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def server():
    with TestClient(app) as client:
        yield client


class Api:
    """One visitor. Background analysis has finished by the time an upload returns."""

    def __init__(self, client: TestClient) -> None:
        new_sessions.reset()
        response = client.post("/api/session")
        assert response.status_code == 201, response.text
        self.client, self.token = client, response.json()["token"]
        self.headers = {"Authorization": f"Bearer {self.token}"}

    def request(self, method: str, path: str, expect: int = 200, **kwargs):
        response = self.client.request(method, f"/api{path}", headers=self.headers, **kwargs)
        assert response.status_code == expect, response.text
        if response.headers.get("content-type", "").startswith("application/json") and response.content:
            return response.json()
        return response

    def get(self, path, expect=200, **kwargs):
        return self.request("GET", path, expect, **kwargs)

    def post(self, path, body=None, expect=200):
        return self.request("POST", path, expect, json=body)

    def upload(self, content: bytes, filename: str = "data.csv", expect: int = 201, **form):
        return self.request("POST", "/datasets", expect, files={"file": (filename, content)}, data=form)


@pytest.fixture
def api(server) -> Api:
    return Api(server)


@pytest.fixture
def other(server) -> Api:
    return Api(server)
