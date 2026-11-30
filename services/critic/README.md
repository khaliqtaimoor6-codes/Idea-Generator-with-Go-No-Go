# M12 Critic & Guardrails

Stub service for `POST /rail` (input rail / injection detection) and `POST /check`
(claim-vs-evidence support) per contracts C5 in `CONTRACTS.md`. Runs in `STUB_MODE=true`
by default.

## Endpoints

- `GET /health` — `{"status": "ok"}`
- `GET /ready` — `{"status": "ready", "stub_mode": true}`
- `POST /rail` — `{"allowed": bool, "reason": str}`; blocks text containing
  "ignore previous instructions" as prompt injection.
- `POST /check` — `{"supported": [bool], "notes": [str]}`; a claim with no
  `evidence_ids` is never supported.

## Config

All configuration comes from environment variables:

- `STUB_MODE` (default `true`): return fixture results.
- `SERVICE_NAME` (default `critic`).
- `SERVICE_VERSION` (default `0.1.0`).

## CI

Added to the `docker` matrix and `test` job in `.github/workflows/pr-checks.yml`.
