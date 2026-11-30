"""Service configuration from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    stub_mode: bool
    service_name: str
    version: str
    pg_dsn: str
    qdrant_url: str
    rerank_threshold: float
    embedding_model: str


def load_settings() -> Settings:
    return Settings(
        stub_mode=os.environ.get("STUB_MODE", "true").lower() == "true",
        service_name=os.environ.get("SERVICE_NAME", "kb"),
        version=os.environ.get("SERVICE_VERSION", "0.1.0"),
        pg_dsn=os.environ.get("KB_DATABASE_URL", ""),
        qdrant_url=os.environ.get("QDRANT_URL", "http://qdrant:6333"),
        rerank_threshold=float(os.environ.get("RERANK_THRESHOLD", "0.7")),
        embedding_model=os.environ.get("EMBEDDING_MODEL", "all-MiniLM-L6-v2"),
    )
