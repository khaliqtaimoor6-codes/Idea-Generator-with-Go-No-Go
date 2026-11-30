import os
import subprocess
import sys
from pathlib import Path

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from src.config import Settings
from src.main import create_app
from src.models import Base

ROOT = Path(__file__).resolve().parents[1]
DIMS = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
PROFILE = {"skills": ["python"], "hours_per_week": 10, "weeks_available": 12, "team_size": 2,
           "compute": "laptop", "goal": "portfolio"}


@pytest.fixture()
def redis():
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture()
def client(redis):
    app = create_app(Settings("sqlite://", "", 60, 30), kv=redis)
    Base.metadata.create_all(app.state.db.engine)
    return TestClient(app)


def register(c, email="a@x.io"):
    r = c.post("/users", json={"email": email, "password": "secret123"})
    assert r.status_code == 201
    return r.json()["id"]


def verdict(idea_id, version=1, label="GO"):
    return {"idea_id": idea_id, "version": version, "run_id": "run_1", "verdict": label,
            "stability": "STABLE", "score": 72.0, "confidence": 0.8,
            "gates": {"evidence": "pass"}, "reasons": [], "weights": {}, "thresholds": {},
            "scores": [{"dimension": d, "score": 3.5, "confidence": 0.8, "evidence_ids": ["c#1"]}
                       for d in DIMS],
            "weakest_dimension": "competition"}


# --- users ----------------------------------------------------------------
def test_register_login_and_duplicate(client):
    register(client)
    assert client.post("/users", json={"email": "A@x.io", "password": "secret123"}).status_code == 409
    assert client.post("/users/login", json={"email": "a@x.io", "password": "secret123"}).status_code == 200
    assert client.post("/users/login", json={"email": "a@x.io", "password": "wrong-pw"}).status_code == 401


def test_register_validates_input(client):
    assert client.post("/users", json={"email": "not-an-email", "password": "secret123"}).status_code == 422
    assert client.post("/users", json={"email": "b@x.io", "password": "short"}).status_code == 422


def test_password_is_hashed(client):
    uid = register(client)
    with client.app.state.db.engine.connect() as c:
        stored = c.exec_driver_sql("SELECT hash FROM users WHERE id=?", (uid,)).scalar()
    assert stored.startswith("scrypt$") and "secret123" not in stored


# --- profiles ---------------------------------------------------------------
def test_profile_create_edit_and_versioning(client):
    uid = register(client)
    assert client.get(f"/profiles/{uid}").status_code == 404
    assert client.put(f"/profiles/{uid}", json=PROFILE).json()["version"] == 1
    assert client.put(f"/profiles/{uid}", json=PROFILE).json()["version"] == 1  # no change
    r = client.put(f"/profiles/{uid}", json={**PROFILE, "hours_per_week": 20})
    assert r.json()["version"] == 2 and r.json()["hours_per_week"] == 20
    contract = client.get(f"/profiles/{uid}/contract").json()
    assert contract["user_id"] == uid and "version" not in contract


def test_profile_for_unknown_user_and_bad_input(client):
    assert client.put("/profiles/nope", json=PROFILE).status_code == 404
    uid = register(client)
    assert client.put(f"/profiles/{uid}", json={**PROFILE, "goal": "fame"}).status_code == 422


# --- ideas, versions, verdicts, compare ----------------------------------------
def test_idea_versions_verdicts_and_history(client):
    uid = register(client)
    idea = client.post("/ideas", json={"user_id": uid, "title": "T", "text": "v1"}).json()
    assert idea["latest_version"] == 1 and idea["latest_verdict"] is None
    v2 = client.post(f"/ideas/{idea['id']}/versions", json={"text": "v2", "change": "narrow"})
    assert v2.json()["version"] == 2
    assert [v["version"] for v in client.get(f"/ideas/{idea['id']}/versions").json()] == [1, 2]

    assert client.post("/verdicts", json={"verdict": verdict(idea["id"], 1, "PIVOT"),
                                          "profile_version": 1}).status_code == 201
    assert client.post("/verdicts", json={"verdict": verdict(idea["id"], 2, "GO"),
                                          "profile_version": 1}).status_code == 201
    assert client.get(f"/ideas/{idea['id']}/verdict").json()["verdict"] == "GO"
    assert client.get(f"/ideas/{idea['id']}/verdict?version=1").json()["verdict"] == "PIVOT"
    listed = client.get(f"/ideas?user_id={uid}").json()
    assert listed[0]["latest_verdict"] == "GO" and listed[0]["latest_version"] == 2


def test_verdict_for_missing_version_is_404(client):
    uid = register(client)
    idea = client.post("/ideas", json={"user_id": uid, "title": "T", "text": "v1"}).json()
    r = client.post("/verdicts", json={"verdict": verdict(idea["id"], 9), "profile_version": 1})
    assert r.status_code == 404


def test_compare_two_ideas(client):
    uid = register(client)
    ids = []
    for t in ("A", "B"):
        i = client.post("/ideas", json={"user_id": uid, "title": t, "text": t}).json()["id"]
        client.post("/verdicts", json={"verdict": verdict(i), "profile_version": 1})
        ids.append(i)
    out = client.get(f"/ideas/compare?a={ids[0]}&b={ids[1]}").json()
    assert set(out) == set(ids) and set(out[ids[0]]["scores"]) == set(DIMS)


def test_conversation_turns(client):
    uid = register(client)
    i = client.post("/ideas", json={"user_id": uid, "title": "T", "text": "x"}).json()["id"]
    client.post(f"/ideas/{i}/conversation", json={"role": "assistant", "content": "Who is the user?"})
    turns = client.post(f"/ideas/{i}/conversation", json={"role": "user", "content": "Students"}).json()
    assert [t["role"] for t in turns] == ["assistant", "user"]


# --- runs and approvals --------------------------------------------------------
def test_run_lifecycle_and_approval(client):
    uid = register(client)
    assert client.post("/runs", json={"run_id": "r1", "user_id": uid, "kind": "validate"}).status_code == 201
    assert client.post("/runs", json={"run_id": "r1", "user_id": uid, "kind": "validate"}).status_code == 409
    a = client.post("/runs/r1/approvals", json={"action": "deep_search", "estimated_cost": 0.05}).json()
    assert client.get("/runs/r1").json()["status"] == "waiting_user"
    d = client.post(f"/runs/r1/approvals/{a['id']}", json={"decision": "declined"}).json()
    assert d["decision"] == "declined"
    assert client.get("/runs/r1").json()["status"] == "cancelled"
    assert client.post(f"/runs/r1/approvals/{a['id']}", json={"decision": "approved"}).status_code == 409
    r = client.patch("/runs/r1", json={"status": "done", "cost": 0.01, "latency": 900}).json()
    assert (r["status"], r["cost"], r["latency"]) == ("done", 0.01, 900)


# --- cache ------------------------------------------------------------------
KEY = {"idea_id": "i1", "version": 1, "profile_version": 1, "rubric_version": "r5", "weights_version": "w1"}


def test_verdict_cache_hit_miss_visible(client, redis):
    r = client.post("/cache/verdict/lookup", json=KEY)
    assert r.headers["X-Cache"] == "MISS" and r.json()["hit"] is False
    assert client.put("/cache/verdict", json={"key": KEY, "verdict": verdict("i1")}).status_code == 204
    r = client.post("/cache/verdict/lookup", json=KEY)
    assert r.headers["X-Cache"] == "HIT" and r.json()["value"]["verdict"] == "GO"
    assert 0 < redis.ttl(r.json()["key"]) <= 60
    m = client.get("/metrics").text
    assert "m2_cache_hits_total 1" in m and "m2_cache_misses_total 1" in m


@pytest.mark.parametrize("field,value", [("profile_version", 2), ("rubric_version", "r6"),
                                         ("weights_version", "w2"), ("version", 2)])
def test_verdict_cache_key_changes_with_every_version(client, field, value):
    client.put("/cache/verdict", json={"key": KEY, "verdict": verdict("i1")})
    assert client.post("/cache/verdict/lookup", json={**KEY, field: value}).json()["hit"] is False


def test_retrieval_cache_key_ignores_filter_order(client):
    body = {"query": "slow export", "filters": {"a": 1, "b": 2}, "kb_version": "kb1", "value": [{"id": 1}]}
    client.put("/cache/retrieval", json=body)
    hit = client.post("/cache/retrieval/lookup",
                      json={"query": "slow export", "filters": {"b": 2, "a": 1}, "kb_version": "kb1"})
    assert hit.json()["hit"] is True
    miss = client.post("/cache/retrieval/lookup", json={"query": "slow export", "kb_version": "kb2"})
    assert miss.json()["hit"] is False


# --- ops ------------------------------------------------------------------
def test_health_and_ready(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json() == {"status": "ready"}


def test_migration_creates_all_tables(tmp_path):
    db = tmp_path / "m.db"
    env = {**os.environ, "APP_DATABASE_URL": f"sqlite:///{db.as_posix()}", "PYTHONPATH": str(ROOT)}
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=env, check=True,
                   capture_output=True)
    tables = set(inspect(create_engine(f"sqlite:///{db.as_posix()}")).get_table_names())
    assert set(Base.metadata.tables) <= tables


def test_losing_a_registration_race_is_a_conflict_not_a_500(client, monkeypatch):
    from src.repositories import RunRepo

    uid = register(client)
    body = {"run_id": "r9", "user_id": uid, "kind": "validate"}
    assert client.post("/runs", json=body).status_code == 201
    monkeypatch.setattr(RunRepo, "get", lambda self, run_id: None)  # both writers saw "not there yet"
    assert client.post("/runs", json=body).status_code == 409
