# M6 Knowledge Base (KB)

Stub service returning fixture evidence for `POST /search` and `GET /stats`
(contracts C1 and C2 in `CONTRACTS.md`). Runs in `STUB_MODE=true` by default so
Taimoor's M3 orchestrator is never blocked.

## Endpoints

- `GET /health` — `{"status": "ok"}`
- `GET /ready` — `{"status": "ready", "stub_mode": true}`
- `POST /search` — returns 4 fixture `EvidenceItem`s from 2+ platforms
  (`card_8f21#c2` hackernews, `card_77a1#c0` github, `card_33b4#c1` hackernews,
  `card_99e2#c0` producthunt), so the evidence gate (3+ sources on 2+ platforms)
  can pass. Supports `sources` and `niche` filters.
- `GET /stats` — returns fixture KB stats (`cards`, `sources`, `freshness_days`,
  `niche_coverage`, `last_ingestion`) used by the M13 drift report.

## Config

All configuration comes from environment variables:

- `STUB_MODE` (default `true`): return fixture data instead of a real search.
- `SERVICE_NAME` (default `kb`).
- `SERVICE_VERSION` (default `0.1.0`).

## CI

Added to the `docker` matrix and `test` job in `.github/workflows/pr-checks.yml`.
