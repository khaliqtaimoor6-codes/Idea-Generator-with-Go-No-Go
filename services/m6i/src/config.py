"""Service configuration from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    stub_mode: bool
    service_name: str
    version: str
    tools_url: str
    dedupe_threshold: float  # 0..1, near-duplicate name similarity threshold
    snapshot_path: str  # persisted cards/chunks; a restart must not re-ingest


def load_settings() -> Settings:
    return Settings(
        stub_mode=os.environ.get("STUB_MODE", "true").lower() == "true",
        service_name=os.environ.get("SERVICE_NAME", "m6i"),
        version=os.environ.get("SERVICE_VERSION", "0.1.0"),
        tools_url=os.environ.get("TOOLS_URL", "http://tools:8000").rstrip("/"),
        dedupe_threshold=float(os.environ.get("DEDUPE_THRESHOLD", "0.85")),
        snapshot_path=os.environ.get("SNAPSHOT_PATH", ""),
    )
