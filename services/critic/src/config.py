"""Service configuration from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    stub_mode: bool
    service_name: str
    version: str
    kb_url: str
    agentops_url: str
    request_timeout: float
    min_token_overlap: float


def load_settings() -> Settings:
    return Settings(
        stub_mode=os.environ.get("STUB_MODE", "true").lower() == "true",
        service_name=os.environ.get("SERVICE_NAME", "critic"),
        version=os.environ.get("SERVICE_VERSION", "0.1.0"),
        kb_url=os.environ.get("KB_URL", "").rstrip("/"),
        agentops_url=os.environ.get("AGENTOPS_URL", "").rstrip("/"),
        request_timeout=float(os.environ.get("REQUEST_TIMEOUT", "15.0")),
        min_token_overlap=float(os.environ.get("MIN_TOKEN_OVERLAP", "0.2")),
    )
