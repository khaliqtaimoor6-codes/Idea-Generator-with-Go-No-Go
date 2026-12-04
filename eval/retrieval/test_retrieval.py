"""Retrieval quality gate: recall@5 on 24 queries against M6's real search code.

Builds the real HybridBackend over the committed M6i snapshot, with a fake
embedder and an empty-Qdrant transport so the test exercises M6's keyword path,
fuse() and rerank() without a live KB or internet. Set KB_URL to test a running
KB over HTTP instead. RECALL_AT5_BASELINE is committed just under the measured
overall recall, so a regression in M6's search fails CI.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from contracts import SearchRequest

REPO = Path(__file__).resolve().parents[2]
QUERIES = Path(__file__).with_name("queries.jsonl")
FIXTURE = REPO / "eval" / "fixtures" / "ingested_cards.jsonl"
BASELINE = float(os.environ.get("RECALL_AT5_BASELINE", "0.95"))
KB_URL = os.environ.get("KB_URL", "").rstrip("/")

# Load M6's real modules from its service dir so its `src.config`/`src.search`
# imports resolve to the KB service (not another service's `src`).
sys.path.insert(0, str(REPO / "services" / "kb"))
import src.main as kb_main  # noqa: E402
import src.search as kb_search  # noqa: E402


class FakeEmbedder:
    def encode(self, texts: list[str]) -> list:
        class V:
            def __init__(self, t: str) -> None:
                self.v = [float(len(t)), float(sum(t.encode()) % 100)]
            def tolist(self) -> list[float]:
                return self.v
        return [V(t) for t in texts]


def empty_qdrant(req: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"result": []})


def backend():
    return kb_search.HybridBackend(
        qdrant_url="http://qdrant", collection="cards",
        client=httpx.AsyncClient(transport=httpx.MockTransport(empty_qdrant)),
        snapshot=FIXTURE, embedder=FakeEmbedder(),
    )


def local_client() -> TestClient:
    settings = kb_main.load_settings().__class__(
        stub_mode=False, service_name="kb", version="0.2.0",
        qdrant_url="http://qdrant", collection="cards", agentops_url="", tools_url="",
        rerank_threshold=0.0, request_timeout=30.0,
        snapshot_path=str(FIXTURE), embedding_model="/usr/local/model",
    )
    return TestClient(kb_main.create_app(settings=settings, backend=backend()))


def load_queries() -> list[dict]:
    return [json.loads(line) for line in QUERIES.read_text().splitlines() if line.strip()]


def recall_at5(query: dict) -> float:
    expected = set(query["expected_card_ids"])
    if not expected:
        return 0.0
    if KB_URL:
        resp = httpx.post(f"{KB_URL}/search", json={"query": query["query"], "k": 5}, timeout=30.0)
        resp.raise_for_status()
        got = {i["card_id"] for i in resp.json()["items"]}
    else:
        payload = SearchRequest(query=query["query"], k=5).model_dump(mode="json")
        resp = local_client().post("/search", json=payload)
        resp.raise_for_status()
        got = {i["card_id"] for i in resp.json()["items"]}
    return len(expected & got) / len(expected)


def test_snapshot_exists():
    assert FIXTURE.exists(), "shared M6i snapshot missing - run ingestion first"


def test_queries_file_has_20plus():
    assert len(load_queries()) >= 20


@pytest.mark.parametrize("query", load_queries(), ids=lambda q: q["id"])
def test_recall_at5_above_baseline(query: dict):
    assert recall_at5(query) >= BASELINE, f"recall@5 for {query['id']} below {BASELINE}"


def test_overall_recall():
    qs = load_queries()
    overall = sum(recall_at5(q) for q in qs) / len(qs)
    print(f"measured overall recall@5: {overall:.3f}")
    assert overall >= BASELINE, f"overall recall@5 {overall:.2f} below baseline {BASELINE}"
