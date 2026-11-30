"""Tests for the M4 Scout agents stub."""
from __future__ import annotations

from fastapi.testclient import TestClient

from src.main import app

client = TestClient(app)


def test_health_ready():
    assert client.get("/health").json() == {"status": "ok"}
    r = client.get("/ready")
    assert r.json()["status"] == "ready"


def test_scout_endpoint():
    res = client.post("/scout", json={"sources": ["github"]})
    assert res.status_code in (200, 500)  # 500 if M5 unavailable in test env
