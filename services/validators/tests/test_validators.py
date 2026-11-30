"""Tests for the M9 Validation scorers stub."""
from __future__ import annotations

from fastapi.testclient import TestClient

from contracts import (
    EvidenceItem,
    Profile,
    ScoreIdeaRequest,
    ScoreIdeaResponse,
)
from src.main import app

client = TestClient(app)

REQ = ScoreIdeaRequest(
    run_id="run_ab12",
    scorer="competition",
    idea_text="A tool that matches study partners by timetable",
    profile=Profile(
        user_id="u_1",
        skills=["python"],
        hours_per_week=10,
        weeks_available=12,
        team_size=2,
        compute="laptop",
        goal="portfolio",
        interests=[],
    ),
    evidence=[
        EvidenceItem(
            evidence_id="card_8f21#c2",
            card_id="card_8f21",
            quote="Finding a study partner is hard",
            source="hackernews",
            url="https://example.org/1",
            retrieved_at="2026-11-28T10:00:00Z",
        )
    ],
)


def test_health_ready():
    assert client.get("/health").json() == {"status": "ok"}
    r = client.get("/ready")
    assert r.json()["status"] == "ready"
    assert r.json()["stub_mode"] is True


def test_score_idea_stub_returns_fixture():
    res = client.post("/score-idea", json=REQ.model_dump(mode="json")).json()
    ScoreIdeaResponse(**res)
    dims = {s["dimension"] for s in res["scores"]}
    assert dims == {"competition", "differentiation"}
    assert all(s["evidence_ids"] for s in res["scores"])
    assert res["duplicate_product"] is not None


def test_scorer_dimensions_match_contract():
    # demand -> demand_pain only
    r = client.post(
        "/score-idea",
        json=REQ.model_copy(update={"scorer": "demand"}).model_dump(mode="json"),
    ).json()
    assert {s["dimension"] for s in r["scores"]} == {"demand_pain"}

    # risk -> risk only
    r = client.post(
        "/score-idea",
        json=REQ.model_copy(update={"scorer": "risk"}).model_dump(mode="json"),
    ).json()
    assert {s["dimension"] for s in r["scores"]} == {"risk"}

    # feasibility includes estimated_effort_hours
    r = client.post(
        "/score-idea",
        json=REQ.model_copy(update={"scorer": "feasibility"}).model_dump(mode="json"),
    ).json()
    assert r["estimated_effort_hours"] == 100.0

    # risk returns None blocker by default (placeholder removed so risk gate passes)
    r = client.post(
        "/score-idea",
        json=REQ.model_copy(update={"scorer": "risk"}).model_dump(mode="json"),
    ).json()
    assert r["risk_blocker"] is None
