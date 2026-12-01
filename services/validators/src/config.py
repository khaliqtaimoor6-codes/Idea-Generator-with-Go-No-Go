"""Service configuration from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    stub_mode: bool
    service_name: str
    version: str
    model_url: str
    tools_url: str
    agentops_url: str
    request_timeout: float
    hosted_model: str


def load_settings() -> Settings:
    return Settings(
        stub_mode=os.environ.get("STUB_MODE", "true").lower() == "true",
        service_name=os.environ.get("SERVICE_NAME", "validators"),
        version=os.environ.get("SERVICE_VERSION", "0.1.0"),
        model_url=os.environ.get("MODEL_URL", "").rstrip("/"),
        tools_url=os.environ.get("TOOLS_URL", "").rstrip("/"),
        agentops_url=os.environ.get("AGENTOPS_URL", "").rstrip("/"),
        request_timeout=float(os.environ.get("REQUEST_TIMEOUT", "20.0")),
        hosted_model=os.environ.get("HOSTED_MODEL", "claude-opus-5-5"),
    )
