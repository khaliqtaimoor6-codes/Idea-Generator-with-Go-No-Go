"""Tests for the M5 Tool Layer stub."""
from __future__ import annotations

from fastapi.testclient import TestClient

from src.main import app

client = TestClient(app)


def test_health_ready():
    assert client.get("/health").json() == {"status": "ok"}
    r = client.get("/ready")
    assert r.json()["status"] == "ready"


def test_fetch_blocked_domain():
    res = client.post("/fetch", json={"url": "https://evil.example.com/x"})
    assert res.status_code == 403


def test_fetch_allowed_domain_shape():
    res = client.post("/fetch", json={"url": "https://news.ycombinator.com/"})
    assert res.status_code in (200, 403)  # 403 if robots.txt blocks


def test_anthropic_without_key():
    res = client.post(
        "/anthropic",
        json={"messages": [{"role": "user", "content": "hi"}]},
    )
    assert res.status_code == 503
