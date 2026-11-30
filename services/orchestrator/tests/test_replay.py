import asyncio

from src.replay import replay
from src.runtime import MemorySink
from tests.fakes import LONG_IDEA, PROFILE, FakeIdeation, FakeKB, FakeScorers, make_deps
from tests.test_api import BODY, client, wait


def record_run(**deps):  # noqa: ANN003, ANN201
    """Run validate through the API and return its trace records."""
    with client(**deps) as c:
        sink = c.app.state.runner.sinks[0]
        assert isinstance(sink, MemorySink)
        run_id = c.post("/validate", json=BODY).json()["run_id"]
        r = wait(c, run_id, ("done",))
        return [x for x in sink.records if x.run_id == run_id], r["result"]["verdict"]


def test_replay_reproduces_verdict_without_calling_any_module():
    records, original = record_run()
    out = asyncio.run(replay(records))
    assert out["original_verdict"] == original == out["replayed_verdict"] and out["same"]


def test_replay_reproduces_abstention_from_recorded_failure():
    records, original = record_run(scorers=FakeScorers(mode={"risk": "timeout"}))
    out = asyncio.run(replay(records))
    assert out["same"] and out["replayed_verdict"] == original


def test_replay_replays_user_decline():
    with client(kb=FakeKB(n=1)) as c:  # thin evidence -> deep search over budget -> asks
        sink = c.app.state.runner.sinks[0]
        run_id = c.post("/validate", json=BODY).json()["run_id"]
        assert wait(c, run_id)["pending"]["kind"] == "approval"
        c.post(f"/runs/{run_id}/approve", json={"approved": False})
        original = wait(c, run_id, ("done",))["result"]["verdict"]
        records = [x for x in sink.records if x.run_id == run_id]
    out = asyncio.run(replay(records))
    assert original == "INSUFFICIENT_EVIDENCE" and out["same"]


def test_inputs_are_in_trace():
    records, _ = record_run()
    first = [r for r in records if r.tool == "run_input"]
    assert first and LONG_IDEA in first[0].output and PROFILE.user_id in first[0].output
    assert make_deps()  # fakes import cleanly


def test_replay_notices_when_what_reaches_the_engine_changed():
    records, _ = record_run()
    changed = [r.model_copy(update={"output": r.output.replace('"score": 4.0', '"score": 0.0')})
               if r.agent.endswith("_scorer") else r for r in records]
    assert changed != records
    out = asyncio.run(replay(changed))
    assert not out["same"] and out["differences"]


def test_replay_covers_the_skeptic_step():
    obj = {"idea_index": 0, "claim": "c", "evidence_ids": ["card_1#c0"], "dimension": "risk"}
    records, _ = record_run(ideation=FakeIdeation([[obj]]))
    assert asyncio.run(replay(records))["same"]
