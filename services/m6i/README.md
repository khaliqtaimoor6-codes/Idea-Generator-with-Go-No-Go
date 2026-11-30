# M6i Ingestion

Turns fetched items into idea cards: dedupe (by URL and near-duplicate name),
chunk keeping `card_id`, embed and index into the KB.

## Endpoints

- `GET /health` — `{"status": "ok"}`
- `GET /ready` — `{"status": "ready", "stub_mode": true}`
- `POST /ingest` — dedupe + chunk fetched items; returns new cards + chunks

## Config

All configuration comes from environment variables:

- `STUB_MODE` (default `true`)
- `SERVICE_NAME` (default `m6i`)
- `SERVICE_VERSION` (default `0.1.0`)
- `TOOLS_URL` (default `http://tools:8000`)
- `REQUEST_TIMEOUT` (default `15.0`)
- `DEDUPE_THRESHOLD` (default `0.85`)

## CI

Added to the `docker-build` matrix and `test` job in
`.github/workflows/pr-checks.yml`.

## k8s

Runs as a CronJob (scheduled) and on demand (triggered via `POST /ingest`).

## Target

- ≥ 1,500 cards from ≥ 3 sources
- Re-runs must not create duplicates (URL + near-duplicate name dedupe)
- Keep a snapshot so demos don't depend on websites being up
