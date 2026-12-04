"""Service configuration from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    stub_mode: bool
    service_name: str
    version: str
    qdrant_url: str
    collection: str
    agentops_url: str
    tools_url: str
    rerank_threshold: float
    request_timeout: float
    snapshot_path: str
    embedding_model: str


def load_settings() -> Settings:
    return Settings(
        stub_mode=os.environ.get("STUB_MODE", "true").lower() == "true",
        service_name=os.environ.get("SERVICE_NAME", "kb"),
        version=os.environ.get("SERVICE_VERSION", "0.1.0"),
        qdrant_url=os.environ.get("QDRANT_URL", "http://qdrant:6333").rstrip("/"),
        collection=os.environ.get("QDRANT_COLLECTION", "idea_cards"),
        agentops_url=os.environ.get("AGENTOPS_URL", "").rstrip("/"),
        tools_url=os.environ.get("TOOLS_URL", "").rstrip("/"),
        rerank_threshold=float(os.environ.get("RERANK_THRESHOLD", "0.0")),
        request_timeout=float(os.environ.get("REQUEST_TIMEOUT", "20.0")),
        snapshot_path=os.environ.get("KB_SNAPSHOT", ""),
        # Baked into the image at build time; no internet needed in the cluster.
        embedding_model=os.environ.get("EMBEDDING_MODEL", "/usr/local/model"),
    )
