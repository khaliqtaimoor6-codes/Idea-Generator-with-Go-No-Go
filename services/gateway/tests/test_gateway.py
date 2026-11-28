import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from src.config import Settings
from src.main import create_app
from src.security import AuthError, RateLimited, RateLimiter, issue_token, read_token

SECRET = "x" * 40
PROFILE = {"hours_per_week": 10, "weeks_available": 12, "team_size": 2, "goal": "portfolio"}


class FakeBackends:
    """In-memory M2 + M3 behind an httpx MockTransport."""

    def __init__(self) -> None:
        self.users: dict[str, str] = {}
        self.profiles: dict[str, dict] = {}
        self.ideas: dict[str, dict] = {}
        self.versions: dict[str, list] = {}
        self.runs: dict[str, dict] = {}
        self.m3_calls: list[tuple[str, str, dict | None]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content) if req.content else None
        host, path, m = req.url.host, req.url.path, req.method
        if host == "m3":
            self.m3_calls.append((m, path, body))
            if path in ("/validate", "/discover") or path.endswith("/whatif"):
                return httpx.Response(202, json={"run_id": f"run_{len(self.m3_calls)}"})
            if path.endswith("/events"):
                return httpx.Response(200, text='data: {"type": "started"}\n\n')
            if path == "/health":
                return httpx.Response(200, json={"status": "ok"})
            return httpx.Response(200, json={"ok": True, "path": path, "body": body})
        # --- M2
        if path == "/users" and m == "POST":
            if body["email"] in self.users:
                return httpx.Response(409, json={"detail": "email already registered"})
            self.users[body["email"]] = f"u{len(self.users) + 1}"
            return httpx.Response(201, json={"id": self.users[body["email"]], "email": body["email"]})
        if path == "/users/login":
            uid = self.users.get(body["email"])
            return (httpx.Response(200, json={"id": uid}) if uid and body["password"] == "secret123"
                    else httpx.Response(401, json={"detail": "invalid email or password"}))
        if path.startswith("/profiles/"):
            uid = path.split("/")[2]
            if m == "PUT":
                v = self.profiles.get(uid, {}).get("version", 0) + 1
                self.profiles[uid] = {**body, "user_id": uid, "version": v}
            if uid not in self.profiles:
                return httpx.Response(404, json={"detail": "profile not found"})
            p = self.profiles[uid]
            if path.endswith("/contract"):
                return httpx.Response(200, json={k: v for k, v in p.items() if k != "version"})
            return httpx.Response(200, json=p)
        if path == "/ideas" and m == "POST":
            iid = f"idea_{len(self.ideas) + 1}"
            self.ideas[iid] = {"id": iid, "user_id": body["user_id"], "title": body["title"]}
            self.versions[iid] = [{"version": 1, "text": body["text"]}]
            return httpx.Response(201, json=self.ideas[iid])
        if path == "/ideas" and m == "GET":
            uid = req.url.params["user_id"]
            return httpx.Response(200, json=[i for i in self.ideas.values() if i["user_id"] == uid])
        if path == "/ideas/compare":
            return httpx.Response(200, json={"a": req.url.params["a"], "b": req.url.params["b"]})
        if path.startswith("/ideas/"):
            iid = path.split("/")[2]
            if iid not in self.ideas:
                return httpx.Response(404, json={"detail": "idea not found"})
            if path.endswith("/versions") and m == "POST":
                v = {"version": len(self.versions[iid]) + 1, "text": body["text"]}
                self.versions[iid].append(v)
                return httpx.Response(201, json=v)
            if path.endswith("/versions"):
                return httpx.Response(200, json=self.versions[iid])
            return httpx.Response(200, json=self.ideas[iid])
        if path == "/runs" and m == "POST":
            self.runs[body["run_id"]] = body
            return httpx.Response(201, json=body)
        if path.startswith("/runs/"):
            r = self.runs.get(path.split("/")[2])
            return httpx.Response(200, json=r) if r else httpx.Response(404, json={"detail": "run not found"})
        if path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(404, json={"detail": f"no fake for {m} {path}"})


@pytest.fixture()
def fake():
    return FakeBackends()


def make(fake, **over):  # noqa: ANN001, ANN003, ANN201
    s = Settings(jwt_secret=SECRET, profile_url="http://m2", orchestrator_url="http://m3", **over)
    return TestClient(create_app(s, httpx.MockTransport(fake)))


def signup(c, email="a@x.io"):  # noqa: ANN001, ANN201
    r = c.post("/api/auth/register", json={"email": email, "password": "secret123"})
    assert r.status_code == 201
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# --- tokens and rate limiter -----------------------------------------------------
def test_token_roundtrip_expiry_and_tamper():
    t = issue_token("u1", SECRET, 60)
    assert read_token(t, SECRET) == "u1"
    with pytest.raises(AuthError):
        read_token(issue_token("u1", SECRET, 60, now=time.time() - 120), SECRET)
    with pytest.raises(AuthError):
        read_token(t, "y" * 40)
    with pytest.raises(AuthError):
        read_token("", SECRET)


def test_rate_limiter_window():
    rl = RateLimiter(2, window_s=10)
    rl.check("k", now=0)
    rl.check("k", now=1)
    with pytest.raises(RateLimited) as e:
        rl.check("k", now=2)
    assert e.value.retry_after >= 1
    rl.check("k", now=10.5)  # first hit left the window
    rl.check("other", now=2)


# --- auth ---------------------------------------------------------------------------
def test_register_login_and_errors_pass_through(fake):
    with make(fake) as c:
        signup(c)
        assert c.post("/api/auth/register", json={"email": "a@x.io", "password": "secret123"}).status_code == 409
        assert c.post("/api/auth/login", json={"email": "a@x.io", "password": "secret123"}).status_code == 200
        assert c.post("/api/auth/login", json={"email": "a@x.io", "password": "wrongpass"}).status_code == 401


def test_protected_routes_need_a_valid_token(fake):
    with make(fake) as c:
        assert c.get("/api/profile").status_code == 401
        assert c.get("/api/profile", headers={"Authorization": "Bearer junk"}).status_code == 401
        assert "m1_unauthorized_total 2" in c.get("/metrics").text


def test_input_validation_rejects_bad_and_unknown_fields(fake):
    with make(fake) as c:
        h = signup(c)
        assert c.put("/api/profile", json={**PROFILE, "team_size": 0}, headers=h).status_code == 422
        assert c.put("/api/profile", json={**PROFILE, "is_admin": True}, headers=h).status_code == 422
        assert c.post("/api/validate", json={"title": "ok title", "idea_text": "short"}, headers=h).status_code == 422
        assert c.post("/api/auth/register", json={"email": "nope", "password": "secret123"}).status_code == 422


def test_auth_endpoints_are_rate_limited_per_ip(fake):
    with make(fake, auth_per_min=2) as c:
        for _ in range(2):
            c.post("/api/auth/login", json={"email": "z@x.io", "password": "secret123"})
        r = c.post("/api/auth/login", json={"email": "z@x.io", "password": "secret123"})
        assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1


# --- runs -----------------------------------------------------------------------------
def test_validate_needs_profile_then_starts_run_and_registers_owner(fake):
    with make(fake) as c:
        h = signup(c)
        body = {"title": "Study buddy", "idea_text": "Match students who study the same course"}
        assert c.post("/api/validate", json=body, headers=h).status_code == 409
        assert c.put("/api/profile", json=PROFILE, headers=h).json()["version"] == 1
        r = c.post("/api/validate", json=body, headers=h).json()
        sent = next(b for m, p, b in fake.m3_calls if p == "/validate")
        assert sent["profile"]["goal"] == "portfolio" and sent["profile_version"] == 1
        assert sent["idea_id"] == r["idea_id"] and fake.runs[r["run_id"]]["user_id"] == "u1"
        assert c.get(f"/api/runs/{r['run_id']}", headers=h).status_code == 200


def test_run_starting_calls_have_a_tighter_limit(fake):
    with make(fake, runs_per_min=1) as c:
        h = signup(c)
        c.put("/api/profile", json=PROFILE, headers=h)
        assert c.post("/api/discover", json={"wish": "edtech"}, headers=h).status_code == 202
        assert c.post("/api/discover", json={}, headers=h).status_code == 429


def test_users_cannot_touch_each_others_runs_or_ideas(fake):
    with make(fake) as c:
        a, b = signup(c, "a@x.io"), signup(c, "b@x.io")
        c.put("/api/profile", json=PROFILE, headers=a)
        r = c.post("/api/validate", json={"title": "Mine", "idea_text": "An idea that belongs to A"},
                   headers=a).json()
        for call in (lambda: c.get(f"/api/runs/{r['run_id']}", headers=b),
                     lambda: c.post(f"/api/runs/{r['run_id']}/approve", json={"approved": True}, headers=b),
                     lambda: c.get(f"/api/ideas/{r['idea_id']}/versions", headers=b),
                     lambda: c.get(f"/api/compare?a={r['idea_id']}&b={r['idea_id']}", headers=b)):
            assert call().status_code == 404
        assert c.get("/api/ideas", headers=b).json() == []


def test_events_stream_accepts_query_token(fake):
    with make(fake) as c:
        r = c.post("/api/auth/register", json={"email": "a@x.io", "password": "secret123"}).json()
        h = {"Authorization": f"Bearer {r['access_token']}"}
        c.put("/api/profile", json=PROFILE, headers=h)
        run = c.post("/api/discover", json={}, headers=h).json()["run_id"]
        ev = c.get(f"/api/runs/{run}/events?token={r['access_token']}")
        assert ev.status_code == 200 and "started" in ev.text
        assert ev.headers["content-type"].startswith("text/event-stream")


def test_answer_approve_challenge_and_whatif_are_forwarded(fake):
    with make(fake) as c:
        h = signup(c)
        c.put("/api/profile", json=PROFILE, headers=h)
        r = c.post("/api/validate", json={"title": "Idea", "idea_text": "Original idea text here"},
                   headers=h).json()
        run, idea = r["run_id"], r["idea_id"]
        c.post(f"/api/runs/{run}/answer", json={"text": "students"}, headers=h)
        c.post(f"/api/runs/{run}/approve", json={"approved": False}, headers=h)
        c.post(f"/api/ideas/{idea}/challenge", headers=h,
               json={"run_id": run, "dimension": "competition", "claim": "Few rivals"})
        w = c.post(f"/api/ideas/{idea}/whatif", json={"run_id": run, "change": "Narrow to law students"},
                   headers=h).json()
        paths = [p for _, p, _ in fake.m3_calls]
        assert f"/runs/{run}/answer" in paths and f"/runs/{run}/approve" in paths
        challenge = next(b for _, p, b in fake.m3_calls if p.endswith("/challenge"))
        assert challenge == {"dimension": "competition", "claim": "Few rivals", "evidence_ids": []}
        whatif = next(b for _, p, b in fake.m3_calls if p.endswith("/whatif"))
        assert w["version"] == 2 and whatif["new_version"] == 2 and "law students" in whatif["idea_text"]
        assert fake.runs[w["run_id"]]["user_id"] == "u1"


def test_upstream_down_gives_502_and_not_ready():
    def down(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    s = Settings(jwt_secret=SECRET, profile_url="http://m2", orchestrator_url="http://m3")
    with TestClient(create_app(s, httpx.MockTransport(down))) as c:
        assert c.post("/api/auth/login", json={"email": "a@x.io", "password": "secret123"}).status_code == 502
        assert c.get("/ready").status_code == 503 and c.get("/health").status_code == 200


def test_missing_secret_refuses_to_start(monkeypatch):
    from src.config import get_settings

    monkeypatch.setenv("JWT_SECRET", "short")
    with pytest.raises(RuntimeError):
        get_settings()
