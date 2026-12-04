"""Tests for the M9 Validation scorers (stub mode and real path)."""
from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from contracts import (
    EvidenceItem,
    Profile,
    ScoreIdeaRequest,
    ScoreIdeaResponse,
)
from src.config import Settings
from src.main import app, create_app

client = TestClient(app)


def real_settings() -> Settings:
    return Settings(
        stub_mode=False,
        service_name="validators",
        version="0.2.0",
        model_url="http://model:8000",
        tools_url="http://tools:8000",
        agentops_url="",
        request_timeout=5.0,
        hosted_model="claude-opus-5-5",
    )


class FakeModel:
    def __init__(self, mode: str = "ok") -> None:
        self.mode = mode

    def __call__(self, req: httpx.Request) -> httpx.Response:
        if self.mode == "model_fail" and req.url.path == "/score":
            return httpx.Response(500)
        if self.mode == "hosted_fail":
            return httpx.Response(500)
        return httpx.Response(
            200,
            json={"score": 4.0, "confidence": 0.75, "reason": "evidence-backed"},
        )


def real_client(mode: str = "ok") -> TestClient:
    return TestClient(
        create_app(settings=real_settings(), transport=httpx.MockTransport(FakeModel(mode)))
    )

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


# --- real-mode tests ----------------------------------------------------------


def test_real_scores_cite_evidence():
    c = real_client()
    res = c.post("/score-idea", json=REQ.model_dump(mode="json"))
    assert res.status_code == 200
    data = res.json()
    ScoreIdeaResponse(**data)
    assert all(s["evidence_ids"] == ["card_8f21#c2"] for s in data["scores"])
    assert {s["dimension"] for s in data["scores"]} == {"competition", "differentiation"}
    assert all(s["score"] == 4.0 for s in data["scores"])


def test_abstention_without_evidence():
    c = real_client()
    body = REQ.model_copy(update={"evidence": []}).model_dump(mode="json")
    data = c.post("/score-idea", json=body).json()
    for s in data["scores"]:
        assert s["score"] == 0.0 and s["confidence"] == 0.0
        assert "abstained" in s["reason"]


def test_hosted_fallback_when_model_down():
    c = real_client(mode="model_fail")
    data = c.post("/score-idea", json=REQ.model_dump(mode="json")).json()
    assert "fallback" in data["model"]


def test_risk_blocker_none_in_real_mode():
    c = real_client()
    body = REQ.model_copy(update={"scorer": "risk"}).model_dump(mode="json")
    data = c.post("/score-idea", json=body).json()
    assert data["risk_blocker"] is None
    assert {s["dimension"] for s in data["scores"]} == {"risk"}


def test_no_model_abstains_instead_of_fabricating_score():
    """Taimoor: a 1-hour student with 'replace Google' must not pass every gate.
    With no model available, every dimension abstains (score 0, confidence 0).
    """
    from src.config import Settings as S
    from src.main import create_app as ca
    no_model = S(
        stub_mode=False, service_name="validators", version="0.2.0",
        model_url="", tools_url="", agentops_url="", request_timeout=5.0,
        hosted_model="claude-opus-5-5",
    )
    c = TestClient(ca(settings=no_model))
    body = REQ.model_dump(mode="json")
    body["idea_text"] = "build a search engine to replace Google"
    body["profile"]["hours_per_week"] = 1
    body["profile"]["weeks_available"] = 1
    for scorer in ("demand", "competition", "feasibility", "risk"):
        b = dict(body, scorer=scorer)
        data = c.post("/score-idea", json=b).json()
        assert all(s["score"] == 0.0 and s["confidence"] == 0.0 for s in data["scores"]), scorer
        assert data["estimated_effort_hours"] is None or scorer != "feasibility"
        assert data["duplicate_product"] is None or scorer != "competition"


class RecordingModel:
    """Fake M10 that records what M9 sends and answers like the fine-tuned scorer."""

    def __init__(self, answer: dict) -> None:
        self.answer, self.sent = answer, []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        import json
        self.sent.append(json.loads(req.content))
        return httpx.Response(200, json=self.answer)


def test_m10_gets_quotes_and_profile_and_extras_come_back():
    fake = RecordingModel({"score": 2.0, "confidence": 0.8, "evidence_ids": ["card_8f21#c2"],
                           "reason": "existing tool", "duplicate_product": "StudyBuddy"})
    c = TestClient(create_app(settings=real_settings(), transport=httpx.MockTransport(fake)))
    data = c.post("/score-idea", json=REQ.model_dump(mode="json")).json()
    sent = fake.sent[0]
    assert sent["evidence"][0]["quote"] == "Finding a study partner is hard"
    assert sent["profile"]["hours_per_week"] == 10 and sent["profile"]["goal"] == "portfolio"
    assert data["duplicate_product"] == "StudyBuddy"
    assert all(s["score"] == 2.0 for s in data["scores"])


def test_model_abstention_is_kept():
    fake = RecordingModel({"score": 0, "confidence": 0, "evidence_ids": [], "reason": "not enough evidence to judge"})
    c = TestClient(create_app(settings=real_settings(), transport=httpx.MockTransport(fake)))
    data = c.post("/score-idea", json=REQ.model_dump(mode="json")).json()
    for s in data["scores"]:
        assert s["score"] == 0 and s["confidence"] == 0 and s["evidence_ids"] == []
    assert data["duplicate_product"] is None
