from datetime import timedelta

import jwt
import pytest

from app.core.security import new_sessions
from app.database.session import SessionLocal
from app.models.entities import AnalysisRun, Dataset, User, utcnow
from app.services import dataset_service
from tests.conftest import Api

CSV = b"a,b\n1,2\n3,\n1,2\n"


def test_no_account_is_needed_and_visitors_are_separate(api, other):
    dataset = api.upload(CSV)["id"]
    assert api.get(f"/diagnostics/{dataset}")["result"]["findings"]
    other.get(f"/datasets/{dataset}", 404)
    assert other.get("/datasets") == []


def test_there_are_no_account_routes(server):
    for path in ("register", "login", "guest", "upgrade", "password", "me"):
        assert server.post(f"/api/auth/{path}", json={}).status_code == 404


@pytest.mark.parametrize("claims, secret", [
    ({"exp": 9999999999}, "x" * 40), ({"exp": 1}, None), ({}, None)])
def test_forged_and_expired_tokens(server, api, claims, secret):
    key = jwt.decode(api.token, options={"verify_signature": False})["sub"]
    token = jwt.encode({"sub": key, **claims}, secret or "test-secret-that-is-long-enough-for-hs256", "HS256")
    for value in (token, "garbage"):
        assert server.get("/api/session", headers={"Authorization": f"Bearer {value}"}).status_code == 401


def test_only_expired_sessions_are_removed(server, api, other):
    old, kept = api.upload(CSV)["id"], other.upload(CSV)["id"]
    owner = api.get("/session")["id"]
    with SessionLocal() as db:
        db.get(User, owner).created_at = utcnow() - timedelta(days=8)
        db.commit()
    Api(server)  # each new session triggers the clean-up
    with SessionLocal() as db:
        assert db.get(User, owner) is None and db.get(Dataset, old) is None and db.get(Dataset, kept)
        assert db.query(AnalysisRun).filter_by(dataset_id=old).count() == 0
    assert not dataset_service.dataset_dir(old).exists() and dataset_service.dataset_dir(kept).exists()
    api.get("/datasets", 401)


def test_deleted_session_cannot_reach_the_next_visitor(server, api, other):
    kept, dataset = other.upload(CSV)["id"], api.upload(CSV)["id"]
    folder = dataset_service.dataset_dir(dataset)
    last = Api(server)
    old_id = last.get("/session")["id"]
    api.request("DELETE", "/session", 204)
    last.request("DELETE", "/session", 204)
    assert not folder.exists()
    fresh = Api(server)
    fresh.upload(CSV)
    assert fresh.get("/session")["id"] == old_id  # SQLite reuses the id, which is why tokens hold a random key
    for gone in (api, last):
        gone.get("/session", 401)
        gone.get("/datasets", 401)
    assert other.get(f"/datasets/{kept}")["status"] == "ready"


def test_new_sessions_are_limited(server):
    new_sessions.reset()
    codes = [server.post("/api/session").status_code for _ in range(61)]
    new_sessions.reset()
    assert codes == [201] * 60 + [429]
