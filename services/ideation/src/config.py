"""M8 settings from environment variables. The Claude API key comes from a k8s Secret.

ANTHROPIC_BASE_URL should point at M5 (the only service allowed to reach the internet), which
forwards to the Claude API; the SDK reads it automatically.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# In the repo this is the root; an image has fewer parents, and sets PROMPTS_DIR instead.
_PARENTS = Path(__file__).resolve().parents
ROOT = _PARENTS[min(3, len(_PARENTS) - 1)]


@dataclass(frozen=True)
class Settings:
    kb_url: str = ""
    niche_url: str = ""
    agentops_url: str = ""
    stub_mode: bool = False  # deterministic ideas from gaps, no LLM (demos without an API key)
    model: str = "claude-opus-5-5"
    max_ideas: int = 5
    max_niches: int = 3
    evidence_per_gap: int = 5
    evidence_per_idea: int = 6
    prompts_dir: Path = ROOT / "prompts"
    timeout_s: float = 60.0
    price_in_per_mtok: float = 4.0  # USD, must match LLM_MODEL
    price_out_per_mtok: float = 20.0
    llm_provider: str = "anthropic"  # anthropic | openai (any OpenAI-compatible endpoint)
    openai_base_url: str = ""  # M5 /openai in the cluster, or the provider's /v1 directly
    openai_api_key: str = ""  # optional through M5: M5 injects its own key
    llm_max_retries: int = 1


def get_settings() -> Settings:
    e = os.environ.get
    return Settings(
        kb_url=e("KB_URL", ""),
        niche_url=e("NICHE_URL", ""),
        agentops_url=e("AGENTOPS_URL", ""),
        stub_mode=e("STUB_MODE", "false").lower() == "true",
        model=e("LLM_MODEL", "claude-opus-5-5"),
        price_in_per_mtok=float(e("LLM_PRICE_IN", "4.0")),
        price_out_per_mtok=float(e("LLM_PRICE_OUT", "20.0")),
        max_ideas=int(e("MAX_IDEAS", "5")),
        prompts_dir=Path(e("PROMPTS_DIR") or (ROOT / "prompts")),
        llm_provider=e("LLM_PROVIDER", "anthropic").lower(),
        openai_base_url=e("OPENAI_BASE_URL", "").rstrip("/"),
        openai_api_key=e("OPENAI_API_KEY", ""),
        llm_max_retries=int(e("LLM_MAX_RETRIES", "1")),
    )
