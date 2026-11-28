import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from contracts import TraceRecord
from src import drift, registry
from src.main import create_app
from src.metrics import summarize
from src.store import TraceStore

NOW = datetime(2026, 11, 28, tzinfo=UTC)


def rec(run="run_1", step=1, agent="demand_scorer", kind="tool_call", **kw) -> TraceRecord:  # noqa: ANN003
    return TraceRecord(run_id=run, step_id=step, agent=agent, kind=kind,
                       ts=kw.pop("ts", NOW.isoformat()), **kw)


def verdict_rec(label: str, run: str = "run_1", ts: datetime = NOW) -> TraceRecord:
    return rec(run=run, step=9, agent="verdict_engine", tool="verdict", cost_usd=0.0,
               output=json.dumps({"verdict": label}), ts=ts.isoformat())


@pytest.fixture()
def client(tmp_path):
    (tmp_path / "rubrics").mkdir()
    (tmp_path / "rubrics" / "demand_pain.yaml").write_text("dimension: demand_pain\nversion: 3\n")
    return TestClient(create_app(str(tmp_path / "traces"), str(tmp_path), kb_url="",
                                 reports_dir=str(tmp_path / "reports")))


# --- store ------------------------------------------------------------------
def test_store_persists_and_reloads(tmp_path):
    s = TraceStore(tmp_path)
    s.append(rec(step=2))
    s.append(rec(step=1))
    assert [r.step_id for r in TraceStore(tmp_path).get("run_1")] == [1, 2]


def test_store_rejects_path_tricks(tmp_path):
    with pytest.raises(ValueError):
        TraceStore(tmp_path).append(rec(run="../../etc/x"))


# --- metrics ------------------------------------------------------------------
def test_summary_counts_everything_the_dashboard_needs():
    recs = [
        rec(step=1, cost_usd=0.001, latency_ms=100, model="scorer-lora@v2"),
        rec(step=2, cost_usd=0.002, latency_ms=300, model="hosted-fallback"),
        rec(step=3, kind="decision", output="reused", cache_hit=True),
        rec(step=4, agent="critic", tool="rail", output='{"allowed": false, "reason": "injection"}'),
        rec(step=5, kind="decision", agent="user", tool="approval", output="approved"),
        rec(step=6, error="TimeoutError"),
        verdict_rec("GO"),
    ]
    s = summarize(recs)
    assert s["cost_usd_total"] == pytest.approx(0.003)
    assert s["cost_per_verdict_usd"] == pytest.approx(0.003)
    assert s["fallbacks"] == 1 and s["blocked_injections"] == 1 and s["errors"] == 1
    assert s["approvals"] == {"approved": 1} and s["verdicts"] == {"GO": 1}
    assert s["cache_hit_rate"] == pytest.approx(1 / 6, abs=1e-4)
    assert s["latency_ms_by_agent"]["demand_scorer"]["p95"] == 300


# --- drift ------------------------------------------------------------------
def test_drift_detects_verdict_shift_and_stale_data():
    old = [verdict_rec("GO", f"r{i}", NOW - timedelta(days=10)) for i in range(4)]
    new = [verdict_rec("NO-GO", f"n{i}", NOW - timedelta(days=1)) for i in range(4)]
    rep = drift.report(old + new, NOW, kb_stats={"freshness_days": 30, "niche_coverage": {"edtech": 2}})
    assert rep["verdicts"]["shift_tv"] == 1.0
    assert len(rep["alerts"]) == 3


def test_drift_with_no_history_has_no_shift():
    rep = drift.report([verdict_rec("GO")], NOW)
    assert rep["verdicts"]["shift_tv"] is None and rep["alerts"] == []


# --- registry -----------------------------------------------------------------
def test_registry_flags_content_change_without_version_bump(tmp_path):
    (tmp_path / "rubrics").mkdir()
    (tmp_path / "prompts").mkdir()
    r = tmp_path / "rubrics" / "risk.yaml"
    r.write_text("dimension: risk\nversion: 1\nanchors: {5: a}\n")
    (tmp_path / "prompts" / "skeptic.md").write_text("version: 2\nArgue against the idea.\n")
    assert registry.main(["--root", str(tmp_path), "--update"]) == 0
    assert registry.main(["--root", str(tmp_path), "--check"]) == 0
    r.write_text("dimension: risk\nversion: 1\nanchors: {5: b}\n")
    assert registry.main(["--root", str(tmp_path), "--check"]) == 1
    r.write_text("dimension: risk\nversion: 2\nanchors: {5: b}\n")
    assert registry.main(["--root", str(tmp_path), "--check"]) == 0
    cur = registry.scan(tmp_path / "rubrics", tmp_path / "prompts")
    assert cur["rubrics/risk.yaml"]["id"] == "risk@v2" and cur["prompts/skeptic.md"]["id"] == "skeptic@v2"


def test_registry_rejects_unversioned_files(tmp_path):
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "x.md").write_text("no version here\n")
    with pytest.raises(ValueError):
        registry.scan(tmp_path / "rubrics", tmp_path / "prompts")


# --- API ------------------------------------------------------------------------
def test_api_trace_write_read_and_metrics(client):
    for r in (rec(step=1, cost_usd=0.001), verdict_rec("PIVOT")):
        assert client.post("/trace", json=r.model_dump(mode="json")).status_code == 201
    assert len(client.get("/runs/run_1/trace").json()) == 2
    assert client.get("/runs/missing/trace").status_code == 404
    assert client.get("/runs").json()[0]["verdicts"] == {"PIVOT": 1}
    assert 'm13_verdicts_total{verdict="PIVOT"} 1' in client.get("/metrics").text
    assert client.get("/stats").json()["runs"] == 1


def test_api_rejects_bad_run_id(client):
    bad = rec(run="a/b").model_dump(mode="json")
    assert client.post("/trace", json=bad).status_code == 422


def test_api_dashboard_registry_drift_and_probes(client):
    assert "AgenticOps" in client.get("/dashboard").text
    assert client.get("/registry").json()["rubrics/demand_pain.yaml"]["id"] == "demand_pain@v3"
    d = client.get("/drift?save=true").json()
    assert d["saved_as"].startswith("drift-")
    assert client.get("/health").status_code == 200 and client.get("/ready").status_code == 200
