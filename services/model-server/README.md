# M10 Model Server

FastAPI wrapper behind `POST /score` for the fine-tuned scorer model (llama.cpp
or a small model). Validates the model's JSON output against `ScoreOut`, retries
once on invalid output, then falls back to the hosted model through M5
`/anthropic`, marking `model` with "fallback". Weights stay out of git.

## Endpoints

- `GET /health` — `{"status": "ok"}`
- `GET /ready` — `{"status": "ready", "stub_mode": bool}`
- `POST /score` — accepts `{dimension, idea_text, evidence_ids, features}` and
  returns `{score, confidence, reason, model}`

## Config

All configuration comes from environment variables:

- `STUB_MODE` (default `true`)
- `MODEL_NAME` (default `scorer-lora@v2`)
- `TOOLS_URL` — M5 Tool Layer base URL for the hosted fallback
- `HOSTED_MODEL` (default `claude-opus-5-5`)
- `HOSTED_PROVIDER` (default `anthropic`; `openai` uses any OpenAI-compatible
  provider through M5's `/openai` route)
- `REQUEST_TIMEOUT` (default `20.0`)
- `MAX_RETRIES` (default `1`)

## CI

Added to the `docker-build` matrix and `test` job in
`.github/workflows/pr-checks.yml`.

## k8s

Weights are a release asset / registry image, never committed. The deployment
mounts the model at runtime; `TOOLS_URL` points to M5 for fallback.
