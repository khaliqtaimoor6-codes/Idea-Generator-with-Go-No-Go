"""The only place M8 talks to a model. Agents depend on the `LLM` protocol, so tests use a fake."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypeVar

import anthropic
import httpx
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


def _json_object(text: str) -> str:
    """The JSON object inside a model answer, with code fences stripped."""
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        t = t.rsplit("```", 1)[0]
    start, end = t.find("{"), t.rfind("}")
    return t[start:end + 1] if start != -1 and end > start else t


class OpenAICompatLLM:
    """Structured output through any OpenAI-compatible /chat/completions endpoint.

    Groq, Gemini's OpenAI endpoint and OpenRouter all speak this format, so one class covers
    them. The answer is validated against `schema`; on invalid JSON we ask once more with the
    error, because free/hosted models break a fixed shape more often than Claude does."""

    def __init__(self, base_url: str, model: str, timeout_s: float, api_key: str = "",
                 max_retries: int = 1, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.base_url, self.model, self.max_retries = base_url.rstrip("/"), model, max_retries
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self.client = httpx.AsyncClient(timeout=timeout_s, headers=headers, transport=transport)

    async def aclose(self) -> None:
        await self.client.aclose()

    async def structured(self, system: str, user: str, schema: type[T]) -> tuple[T, Usage]:
        t0 = time.perf_counter()
        messages: list[dict[str, str]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": user + "\n\nReply with one JSON object that matches this "
             "JSON schema (no prose, no code fences):\n" + json.dumps(schema.model_json_schema())},
        ]
        last = "no answer"
        for _ in range(self.max_retries + 1):
            try:
                resp = await self.client.post(f"{self.base_url}/chat/completions", json={
                    "model": self.model, "messages": messages, "temperature": 0})
                resp.raise_for_status()
            except httpx.HTTPStatusError as e:
                if e.response.status_code == 429:
                    raise LLMError("rate limited by the model API") from e
                raise LLMError(f"model API error {e.response.status_code}") from e
            except httpx.HTTPError as e:
                raise LLMError("cannot reach the model API (check OPENAI_BASE_URL / M5)") from e
            data = resp.json()
            content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            try:
                out = schema.model_validate_json(_json_object(content))
            except ValueError as e:  # JSONDecodeError and pydantic ValidationError
                last = str(e)[:200]
                messages += [{"role": "assistant", "content": content},
                             {"role": "user", "content": f"That was not valid: {last}. "
                                                        "Reply with only the JSON object."}]
                continue
            u = data.get("usage") or {}
            return out, Usage(int(u.get("prompt_tokens", 0)), int(u.get("completion_tokens", 0)),
                              int((time.perf_counter() - t0) * 1000), data.get("model") or self.model)
        raise LLMError(f"no valid structured output after {self.max_retries + 1} attempts: {last}")
