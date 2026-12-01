"""Service configuration from environment variables."""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    stub_mode: bool
    service_name: str
    version: str
    snapshot_path: str
    agentops_url: str
    rising_slope: float
    saturated_slope: float
    min_niche_size: int


def load_settings() -> Settings:
    return Settings(
        stub_mode=os.environ.get("STUB_MODE", "true").lower() == "true",
        service_name=os.environ.get("SERVICE_NAME", "niche"),
        version=os.environ.get("SERVICE_VERSION", "0.1.0"),
        snapshot_path=os.environ.get("KB_SNAPSHOT", ""),
        agentops_url=os.environ.get("AGENTOPS_URL", "").rstrip("/"),
        rising_slope=float(os.environ.get("RISING_SLOPE", "0.1")),
        saturated_slope=float(os.environ.get("SATURATED_SLOPE", "-0.05")),
        min_niche_size=int(os.environ.get("MIN_NICHE_SIZE", "2")),
    )
