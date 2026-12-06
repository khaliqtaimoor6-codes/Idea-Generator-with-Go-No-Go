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
        return {"score": 4.0, "confidence": 0.7, "reason": "evidence-backed", "evidence_ids": ["card_8f21#c2"]}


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


class HostedOpenAI:
    def __init__(self) -> None:
        self.paths: list[str] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.paths.append(req.url.path)
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({
            "score": 3.0, "confidence": 0.6, "reason": "hosted"})}}]})


def test_hosted_fallback_can_use_the_openai_format():
    from dataclasses import replace
    hosted = HostedOpenAI()
    s = replace(make_settings(), hosted_provider="openai")
    c = TestClient(create_app(settings=s, scorer=BadScorer(), transport=httpx.MockTransport(hosted)))
    res = c.post("/score", json=REQ.model_dump()).json()
    assert res["score"] == 3.0 and "fallback" in res["model"]
    assert hosted.paths == ["/openai/chat/completions"]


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


# --- llama.cpp backend (the fine-tuned GGUF) ---

PROFILE = {"user_id": "u", "skills": ["python"], "hours_per_week": 5.0, "weeks_available": 12.0,
           "team_size": 1, "compute": "laptop", "goal": "learning", "interests": []}
EVIDENCE = [{"evidence_id": "card_a#c0", "source": "hackernews", "quote": "Founders overspend on LLM APIs"},
            {"evidence_id": "card_b#c0", "source": "github", "quote": "SpendLens tracks AI spend"}]
LREQ = {"dimension": "feasibility", "idea_text": "An LLM spend dashboard", "profile": PROFILE, "evidence": EVIDENCE,
        "evidence_ids": ["card_a#c0", "card_b#c0"]}


class Llama:
    """Fake llama-server: records the prompt and answers with a fixed reply."""

    def __init__(self, reply: str) -> None:
        self.reply, self.bodies = reply, []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(req.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": self.reply}}]})


def llama_app(reply: str) -> tuple[TestClient, Llama]:
    from dataclasses import replace
    from pathlib import Path
    fake = Llama(reply)
    rubrics = Path(__file__).resolve().parents[3] / "rubrics"
    s = replace(make_settings(), llama_url="http://llama:8080", rubrics_dir=str(rubrics), tools_url="")
    return TestClient(create_app(settings=s, transport=httpx.MockTransport(fake))), fake


def test_llama_prompt_matches_training_format():
    c, fake = llama_app('{"score": 4, "confidence": 0.8, "evidence_ids": ["card_a#c0"], "reason": "fits",'
                        ' "estimated_effort_hours": 60}')
    res = c.post("/score", json=LREQ).json()
    assert res["score"] == 4 and res["evidence_ids"] == ["card_a#c0"] and res["estimated_effort_hours"] == 60
    user = fake.bodies[0]["messages"][1]["content"]
    assert "Student: 5 h/week for 12 weeks, team of 1, skills: python, goal: learning" in user
    assert "[card_a#c0] (hackernews) Founders overspend on LLM APIs" in user
    assert 'Also return "estimated_effort_hours".' in user
    assert fake.bodies[0]["temperature"] == 0


def test_llama_made_up_ids_become_abstention():
    c, _ = llama_app('```json\n{"score": 5, "confidence": 0.8, "evidence_ids": ["card_zzz#c9"], "reason": "x"}\n```')
    res = c.post("/score", json=LREQ).json()
    assert res["score"] == 0 and res["confidence"] == 0 and res["evidence_ids"] == []


def test_llama_drops_unknown_ids_keeps_real_ones():
    c, _ = llama_app('{"score": 3, "confidence": 0.8, "evidence_ids": ["card_b#c0", "card_zzz#c9"], "reason": "x"}')
    assert c.post("/score", json=LREQ).json()["evidence_ids"] == ["card_b#c0"]


def test_llama_abstention_passes_through():
    c, _ = llama_app('{"score": 0, "confidence": 0, "evidence_ids": [], "reason": "not enough evidence to judge"}')
    res = c.post("/score", json=LREQ).json()
    assert res["score"] == 0 and res["confidence"] == 0


def test_bad_output_without_fallback_is_503_not_crash():
    c, _ = llama_app('```json\n{"score": 2, "evidence_ids": [card_a]}\n```')  # invalid JSON, like the base model
    assert c.post("/score", json=LREQ).status_code == 503


def test_only_the_top_5_evidence_items_reach_the_model():
    """Training showed the top 5 chunks. M9 sends 10; the model must see (and may cite) only the first 5."""
    ev = [{"evidence_id": f"card_{i}#c0", "source": "github", "quote": f"quote {i}"} for i in range(10)]
    c, fake = llama_app('{"score": 3, "confidence": 0.7, "evidence_ids": ["card_7#c0", "card_1#c0"], "reason": "x"}')
    res = c.post("/score", json={**LREQ, "evidence": ev, "evidence_ids": [e["evidence_id"] for e in ev]}).json()
    user = fake.bodies[0]["messages"][1]["content"]
    assert "[card_4#c0]" in user and "[card_5#c0]" not in user
    assert res["evidence_ids"] == ["card_1#c0"]  # card_7 was never shown, so it cannot be cited
