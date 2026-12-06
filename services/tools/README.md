# M5 Tool Layer

The only service allowed to reach the internet.  Every network request from
scouts (M4), ingestion (M6i) and hosted-LLM fallbacks (M8/M9) must go through
M5.  Runs in `STUB_MODE=true` by default so the system can boot without any
external access.

## Endpoints

- `GET /health` — `{"status": "ok"}`
- `GET /ready` — `{"status": "ready", "stub_mode": true}`
- `POST /fetch` — fetch a URL through the allow-list / rate-limit / robots.txt /
  back-off / sanitise pipeline.  Returns the sanitised body.
- `POST /anthropic` — passthrough to the Anthropic API (requires
  `ANTHROPIC_API_KEY` from a k8s Secret).  Used by M8 ideation and the M9
  hosted-model fallback.
- `POST /openai/{path}` (and `/openai` → `chat/completions`) — passthrough to
  any OpenAI-compatible provider (Groq, Gemini, OpenRouter) at
  `OPENAI_BASE_URL`, with `OPENAI_API_KEY` injected as a Bearer token.  The
  provider host must be in `ALLOWED_DOMAINS`.

## Pipeline

1. **Allow-list** — only domains in `ALLOWED_DOMAINS` are reachable.
2. **robots.txt** — fetched and parsed; `Disallow: /` blocks the URL.
3. **Per-domain rate limit** — `RATE_LIMIT_PER_DOMAIN` requests/second.
4. **Back-off** — exponential retry on `httpx.HTTPError`.
5. **Sanitiser** — strips prompt-injection patterns from fetched text.
6. **Cache** — 5-minute TTL per URL.

## Config

All configuration comes from environment variables:

- `STUB_MODE` (default `true`)
- `SERVICE_NAME` (default `tools`)
- `SERVICE_VERSION` (default `0.1.0`)
- `ANTHROPIC_API_KEY` — from a k8s Secret, never committed
- `OPENAI_API_KEY` / `OPENAI_BASE_URL` — optional OpenAI-compatible provider
- `ALLOWED_DOMAINS` — comma-separated (default: news.ycombinator.com,
  api.github.com, raw.githubusercontent.com)
- `RATE_LIMIT_PER_DOMAIN` (default `1.0`)
- `REQUEST_TIMEOUT` (default `15.0`)
- `MAX_RETRIES` (default `3`)
- `BACKOFF_BASE` (default `1.0`)

## k8s

The Deployment must be named `tools` with label `app: tools` — that label is
what the NetworkPolicy uses to permit internet egress.

## CI

Added to the `docker-build` matrix and `test` job in
`.github/workflows/pr-checks.yml`.
