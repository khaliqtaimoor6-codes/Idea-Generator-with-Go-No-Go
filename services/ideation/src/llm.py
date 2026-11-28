"""The only place M8 talks to a model. Agents depend on the `LLM` protocol, so tests use a fake."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypeVar

import anthropic
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    pass


@dataclass
class Usage:
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    model: str = ""


class LLM(Protocol):
    async def structured(self, system: str, user: str, schema: type[T]) -> tuple[T, Usage]: ...


def load_prompt(prompts_dir: Path, name: str) -> tuple[str, str]:
    """Returns (version id like 'ideator@v1', prompt body without the version line)."""
    text = (prompts_dir / f"{name}.md").read_text(encoding="utf-8")
    first, _, body = text.partition("\n")
    if not first.startswith("version:"):
        raise ValueError(f"{name}.md must start with 'version: N'")
    return f"{name}@v{first.split(':', 1)[1].strip()}", body.strip()


class ClaudeLLM:
    """Structured output through the official SDK; the response is validated against `schema`."""

    def __init__(self, model: str, timeout_s: float) -> None:
        self.model = model
        self.client = anthropic.AsyncAnthropic(timeout=timeout_s, max_retries=2)

    async def structured(self, system: str, user: str, schema: type[T]) -> tuple[T, Usage]:
        t0 = time.perf_counter()
        try:
            resp = await self.client.messages.parse(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_format=schema,
            )
        except anthropic.RateLimitError as e:
            raise LLMError("rate limited by the model API") from e
        except anthropic.APIStatusError as e:
            raise LLMError(f"model API error {e.status_code}") from e
        except anthropic.APIConnectionError as e:
            raise LLMError("cannot reach the model API (check ANTHROPIC_BASE_URL / M5)") from e
        usage = Usage(
            resp.usage.input_tokens,
            resp.usage.output_tokens,
            int((time.perf_counter() - t0) * 1000),
            resp.model,
        )
        if resp.stop_reason == "refusal":
            raise LLMError("model declined the request")
        if resp.stop_reason == "max_tokens" or resp.parsed_output is None:
            raise LLMError(f"no valid structured output (stop_reason={resp.stop_reason})")
        return resp.parsed_output, usage
