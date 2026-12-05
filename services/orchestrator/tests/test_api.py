import json
import time

from fastapi.testclient import TestClient

from src.config import Limits, Settings
from src.main import create_app
from src.runtime import MemorySink
from tests.fakes import LONG_IDEA, PROFILE, FakeKB, make_deps

BODY = {"user_id": "u1", "idea_id": "idea_1", "idea_text": LONG_IDEA,
        "profile": PROFILE.model_dump(mode="json")}


def client(max_cost=0.01, **deps):  # noqa: ANN001, ANN003, ANN201
    s = Settings(timeout_s=0.5, retries=0, limits=Limits(max_cost_usd=max_cost))
    return TestClient(create_app(s, make_deps(**deps), sinks=[MemorySink()]))


def wait(c, run_id, states=("done", "failed", "cancelled", "rejected", "waiting_user")):  # noqa: ANN001, ANN201
    for _ in range(400):
        r = c.get(f"/runs/{run_id}").json()
        if r["state"] in states:
            return r
        time.sleep(0.01)
    raise AssertionError(r)


def test_validate_run_end_to_end_with_event_stream():
    with client() as c:
        run_id = c.post("/validate", json=BODY).json()["run_id"]
        r = wait(c, run_id)
        assert r["state"] == "done" and r["result"]["verdict"] == "GO"
        events = [json.loads(line[6:]) for line in c.get(f"/runs/{run_id}/events").text.splitlines()
                  if line.startswith("data: ")]
        types = [e["type"] for e in events]
        assert types[0] == "started" and types[-1] == "finished" and "tool_call" in types
        assert all("budget" in e for e in events)


def test_answer_and_approve_flow_and_conflicts():
    with client(kb=FakeKB(n=1)) as c:
        run_id = c.post("/validate", json={**BODY, "idea_text": "Study buddy app"}).json()["run_id"]
        assert wait(c, run_id)["pending"]["kind"] == "question"
        assert c.post(f"/runs/{run_id}/approve", json={"approved": True}).status_code == 409
        assert c.post(f"/runs/{run_id}/answer", json={"text": "CS students"}).status_code == 200
        time.sleep(0.05)
        r = wait(c, run_id)
        assert r["pending"]["kind"] == "approval" and r["pending"]["estimated_cost_usd"] > 0
        c.post(f"/runs/{run_id}/approve", json={"approved": False})
        assert wait(c, run_id, ("done",))["result"]["verdict"] == "INSUFFICIENT_EVIDENCE"


def test_whatif_creates_new_version_reusing_unchanged_steps():
    with client() as c:
        first = c.post("/validate", json=BODY).json()["run_id"]
        wait(c, first, ("done",))
        prof = {**BODY["profile"], "hours_per_week": 20}
        second = c.post(f"/runs/{first}/whatif", json={"profile": prof, "new_version": 2}).json()["run_id"]
        r = wait(c, second, ("done",))
        assert r["result"]["version"] == 2
        assert c.app.state.runner.deps.scorers.calls[4:] == ["feasibility"]


def test_discover_and_unknown_run_and_ops():
    with client(max_cost=1.0) as c:
        run_id = c.post("/discover", json={"user_id": "u1", "profile": BODY["profile"]}).json()["run_id"]
        assert len(wait(c, run_id, ("done",))["result"]["ideas"]) == 3
        assert c.get("/runs/nope").status_code == 404
        assert c.post(f"/runs/{run_id}/whatif", json={"new_version": 2}).status_code == 409
        assert c.get("/health").json()["status"] == "ok"
        assert 'm3_runs{state="done"} 1' in c.get("/metrics").text


def test_challenge_defends_supported_claim_and_removes_unsupported_one():
    with client() as c:
        run_id = c.post("/validate", json=BODY).json()["run_id"]
        before = wait(c, run_id, ("done",))["result"]
        ok = c.post(f"/runs/{run_id}/challenge",
                    json={"dimension": "competition", "claim": "Few rivals", "evidence_ids": ["card_1#c0"]})
        assert ok.json()["outcome"] == "defended" and ok.json()["verdict"]["score"] == before["score"]
        bad = c.post(f"/runs/{run_id}/challenge", json={"dimension": "competition", "claim": "Few rivals"})
        comp = next(x for x in bad.json()["verdict"]["scores"] if x["dimension"] == "competition")
        assert bad.json()["outcome"] == "removed" and comp["score"] == 3.5
        assert c.get(f"/runs/{run_id}").json()["result"]["score"] < before["score"]


def test_challenge_needs_finished_run():
    with client(max_cost=1.0) as c:
        run_id = c.post("/discover", json={"user_id": "u1", "profile": BODY["profile"]}).json()["run_id"]
        wait(c, run_id, ("done",))
        r = c.post(f"/runs/{run_id}/challenge", json={"dimension": "risk", "claim": "x"})
        assert r.status_code == 409


def test_repeated_challenges_never_lower_a_score_by_more_than_one():
    with client() as c:
        run_id = c.post("/validate", json=BODY).json()["run_id"]
        wait(c, run_id, ("done",))
        for _ in range(4):
            r = c.post(f"/runs/{run_id}/challenge", json={"dimension": "risk", "claim": "x"}).json()
        assert next(s["score"] for s in r["verdict"]["scores"] if s["dimension"] == "risk") == 3.0


def test_status_carries_evidence_urls_for_the_verdict_card():
    with client() as c:
        run_id = c.post("/validate", json=BODY).json()["run_id"]
        assert wait(c, run_id, ("done",))["evidence"]["card_0#c0"]["url"] == "https://example.org/0"


def test_second_answer_to_the_same_prompt_is_a_conflict_not_a_crash():
    with client(kb=FakeKB(n=1)) as c:
        run_id = c.post("/validate", json=BODY).json()["run_id"]
        wait(c, run_id)
        ctx = c.app.state.runner.runs[run_id]
        assert ctx.pending["kind"] == "approval"
        first = c.post(f"/runs/{run_id}/approve", json={"approved": False}).status_code
        wait(c, run_id, ("done",))
        assert (first, c.post(f"/runs/{run_id}/approve", json={"approved": True}).status_code) == (200, 409)


def test_approvals_are_saved_to_m2():
    from tests.fakes import FakeStore

    class Store(FakeStore):
        saved: list = []

        async def record_approval(self, run_id, action, cost, approved):  # noqa: ANN001, ANN202
            self.saved.append((action, cost, approved))

    store = Store()
    with client(kb=FakeKB(n=1), store=store) as c:
        run_id = c.post("/validate", json=BODY).json()["run_id"]
        wait(c, run_id)
        c.post(f"/runs/{run_id}/approve", json={"approved": False})
        wait(c, run_id, ("done",))
    assert store.saved == [("deep_search", 0.02, False)]




def test_event_stream_sends_keepalive_while_waiting(monkeypatch):  # noqa: ANN001
    """A slow step (CPU scorer) must not leave the SSE connection silent long enough to time out."""
    from src import runtime

    calls = {"n": 0}

    async def fake_wait(self, after, timeout=15.0):  # noqa: ANN001, ANN202
        calls["n"] += 1
        if calls["n"] > 1:  # first wait: nothing new (a timeout); second: the run finishes
            self.events.append({"type": "finished", "budget": {}})

    with client(kb=FakeKB(n=1)) as c:
        run_id = c.post("/validate", json={**BODY, "idea_text": "Study buddy app"}).json()["run_id"]
        assert wait(c, run_id)["state"] == "waiting_user"
        monkeypatch.setattr(runtime.RunContext, "wait_event", fake_wait)
        lines = c.get(f"/runs/{run_id}/events").text.splitlines()
    assert ": keepalive" in lines
    assert lines.index(": keepalive") < max(i for i, x in enumerate(lines) if '"finished"' in x)
