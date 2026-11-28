# M7 Niche & Trend Analyst

Stub service returning fixture niches and gaps for `GET /niches` and `GET /gaps`
(contract C3 in `CONTRACTS.md`). Runs in `STUB_MODE=true` by default.

## Endpoints

- `GET /health` — `{"status": "ok"}`
- `GET /ready` — `{"status": "ready", "stub_mode": true}`
- `GET /niches?wish=&goal=` — returns fixture niches (trend: rising | flat | saturated)
- `GET /gaps?niche=` — returns fixture gaps, each citing `evidence_ids`

## Config

All configuration comes from environment variables:

- `STUB_MODE` (default `true`): return fixture data.
- `SERVICE_NAME` (default `niche`).
- `SERVICE_VERSION` (default `0.1.0`).

## CI

Added to the `docker` matrix and `test` job in `.github/workflows/pr-checks.yml`.
