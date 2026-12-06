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
    llama_url: str = ""  # llama.cpp server running the fine-tuned GGUF
    rubrics_dir: str = "rubrics"
    hosted_provider: str = "anthropic"  # anthropic | openai (through M5's matching passthrough)


def load_settings() -> Settings:
    return Settings(
        stub_mode=os.environ.get("STUB_MODE", "true").lower() == "true",
        service_name=os.environ.get("SERVICE_NAME", "model-server"),
        version=os.environ.get("SERVICE_VERSION", "0.1.0"),
        model_name=os.environ.get("MODEL_NAME", "scorer-qwen1.5b-qlora-q8_0"),
        tools_url=os.environ.get("TOOLS_URL", "").rstrip("/"),
        hosted_model=os.environ.get("HOSTED_MODEL", "claude-opus-5-5"),
        request_timeout=float(os.environ.get("REQUEST_TIMEOUT", "20.0")),
        max_retries=int(os.environ.get("MAX_RETRIES", "1")),
        llama_url=os.environ.get("LLAMA_URL", "").rstrip("/"),
        rubrics_dir=os.environ.get("RUBRICS_DIR", "rubrics"),
        hosted_provider=os.environ.get("HOSTED_PROVIDER", "anthropic").lower(),
    )
