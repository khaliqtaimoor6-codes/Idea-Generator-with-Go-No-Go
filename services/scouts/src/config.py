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
    request_timeout: float


def load_settings() -> Settings:
    return Settings(
        stub_mode=os.environ.get("STUB_MODE", "true").lower() == "true",
        service_name=os.environ.get("SERVICE_NAME", "scouts"),
        version=os.environ.get("SERVICE_VERSION", "0.1.0"),
        tools_url=os.environ.get("TOOLS_URL", "http://tools:8000").rstrip("/"),
        request_timeout=float(os.environ.get("REQUEST_TIMEOUT", "15.0")),
    )
