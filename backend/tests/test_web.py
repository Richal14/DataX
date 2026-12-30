"""The interface served by the API, as on the hosted site."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import web
from app.core.config import get_settings


@pytest.fixture
def site(tmp_path):
    (tmp_path / "secret.txt").write_text("private")
    root = tmp_path / "dist"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<title>DataX</title>")
    (root / "assets" / "app-1a2b.js").write_text("run()")
    app = FastAPI(docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)  # as in app.main
    web.serve(app, root)
    return TestClient(app)


def test_every_page_address_opens_the_interface(site):
    for path in ("/", "/quality", "/datasets/5", "/docs"):
        reply = site.get(path)
        assert reply.status_code == 200 and "DataX" in reply.text and reply.headers["cache-control"] == "no-cache"
        assert reply.headers["x-frame-options"] == "DENY"
    assert "immutable" in site.get("/assets/app-1a2b.js").headers["cache-control"]


def test_unknown_api_addresses_and_files_outside_are_not_served(site):
    assert site.get("/api/nothing").status_code == site.get("/assets/gone.js").status_code == 404
    for path in ("/..%2fsecret.txt", "/%2e%2e/secret.txt", "/assets/..%2f..%2fsecret.txt", "/..%5csecret.txt"):
        assert "private" not in site.get(path).text


def test_a_missing_build_is_reported(tmp_path):
    with pytest.raises(RuntimeError, match="npm run build"):
        web.serve(FastAPI(), tmp_path)


def test_visitors_are_told_when_storage_is_temporary(api, monkeypatch):
    assert api.get("/session")["temporary_storage"] is False
    monkeypatch.setattr(get_settings(), "temporary_storage", True)
    assert api.get("/session")["temporary_storage"] is api.get("/datasets/limits")["temporary_storage"] is True
