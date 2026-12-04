"""Service configuration from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    stub_mode: bool
    service_name: str
    version: str
    model_name: str
    tools_url: str
    hosted_model: str
    request_timeout: float
    max_retries: int


def load_settings() -> Settings:
    return Settings(
        stub_mode=os.environ.get("STUB_MODE", "true").lower() == "true",
        service_name=os.environ.get("SERVICE_NAME", "model-server"),
        version=os.environ.get("SERVICE_VERSION", "0.1.0"),
        model_name=os.environ.get("MODEL_NAME", "scorer-lora@v2"),
        tools_url=os.environ.get("TOOLS_URL", "").rstrip("/"),
        hosted_model=os.environ.get("HOSTED_MODEL", "claude-opus-5-5"),
        request_timeout=float(os.environ.get("REQUEST_TIMEOUT", "20.0")),
        max_retries=int(os.environ.get("MAX_RETRIES", "1")),
    )
