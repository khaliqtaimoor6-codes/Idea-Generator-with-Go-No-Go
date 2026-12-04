"""Tests for the M10 Model Server: schema check, retry, hosted fallback."""
from __future__ import annotations

import json

import httpx
from fastapi.testclient import TestClient

from src.config import Settings
from src.main import ScoreIn, create_app


def make_settings() -> Settings:
    return Settings(
        stub_mode=False,
        service_name="model-server",
        version="0.2.0",
        model_name="scorer-lora@v2",
        tools_url="http://tools:8000",
        hosted_model="claude-opus-5-5",
        request_timeout=5.0,
        max_retries=1,
    )


REQ = ScoreIn(dimension="demand_pain", idea_text="A study partner tool", evidence_ids=["card_8f21#c2"])


class GoodScorer:
    async def generate(self, req: ScoreIn) -> dict:
        return {"score": 4.0, "confidence": 0.7, "reason": "evidence-backed"}


class BadScorer:
    def __init__(self) -> None:
        self.calls = 0

    async def generate(self, req: ScoreIn) -> dict:
        self.calls += 1
        return {"score": 9.0, "confidence": 0.7}  # score > 5 -> invalid


class Hosted:
    def __call__(self, req: httpx.Request) -> httpx.Response:
        # M5 #18 returns the raw Anthropic response: content is text blocks.
        return httpx.Response(200, json={"content": [{"type": "text", "text": json.dumps({
            "score": 3.0, "confidence": 0.6, "reason": "hosted"
        })}]})


def test_health_ready():
    c = TestClient(create_app(settings=make_settings()))
    assert c.get("/health").json() == {"status": "ok"}
    assert c.get("/ready").json()["status"] == "ready"


def test_valid_output():
    c = TestClient(create_app(settings=make_settings(), scorer=GoodScorer()))
    res = c.post("/score", json=REQ.model_dump()).json()
    assert res["score"] == 4.0
    assert res["model"] == "scorer-lora@v2"


def test_retry_then_hosted_fallback():
    bad = BadScorer()
    transport = httpx.MockTransport(Hosted())
    c = TestClient(create_app(settings=make_settings(), scorer=bad, transport=transport))
    res = c.post("/score", json=REQ.model_dump()).json()
    assert bad.calls == 2  # initial + 1 retry
    assert "fallback" in res["model"]
    assert res["score"] == 3.0


def test_stub_mode():
    c = TestClient(create_app(settings=Settings(
        stub_mode=True, service_name="model-server", version="0.1.0",
        model_name="scorer-lora@v2", tools_url="", hosted_model="",
        request_timeout=5.0, max_retries=1,
    )))
    res = c.post("/score", json=REQ.model_dump()).json()
    assert res["score"] == 3.0


def test_real_mode_without_model_returns_503():
    """Taimoor: 'replace Google' for a 1-hour student must not get a 3.0.
    With no real model loaded, /score returns 503 so M9 abstains.
    """
    real = Settings(
        stub_mode=False, service_name="model-server", version="0.2.0",
        model_name="scorer-lora@v2", tools_url="", hosted_model="",
        request_timeout=5.0, max_retries=1,
    )
    c = TestClient(create_app(settings=real))
    r = c.post("/score", json=REQ.model_dump())
    assert r.status_code == 503


def test_stub_mode_model_says_stub():
    stub = make_settings().__class__(
        stub_mode=True, service_name="model-server", version="0.1.0",
        model_name="scorer-lora@v2", tools_url="", hosted_model="",
        request_timeout=5.0, max_retries=1,
    )
    c = TestClient(create_app(settings=stub))
    assert c.post("/score", json=REQ.model_dump()).json()["model"] == "stub"
