# M7 Niche & Trend Analyst stub

Cluster M6i cards into named niches with monthly time series and trend labels,
plus list gaps with evidence ids.

## Endpoints

- `GET /health` — `{"status": "ok"}`
- `GET /ready` — `{"status": "ready", "stub_mode": true}`
- `GET /niches?wish=&goal=` — list niches with trend labels (C3 contract)
- `GET /gaps?niche=` — list gaps with evidence ids (C3 contract)
- `GET /trend/{niche}` — trend info for a single niche

## Config

All configuration comes from environment variables:

- `STUB_MODE` (default `true`): return fixture data.
- `SERVICE_NAME` (default `m7-niche`).
- `SERVICE_VERSION` (default `0.1.0`).

## CI

Added to the `docker-build` matrix and `test` job in
`.github/workflows/pr-checks.yml`.

## k8s

Deployed as `services/m7-niche` Deployment; ConfigMap holds env vars.

## Definition of done

- Contract endpoints match CONTRACTS.md; responses validate against
  `libs/contracts`.
- `/health` and `/ready` work; config from env vars (no localhost in image).
- Unit + behaviour tests run in CI.
- Multi-stage, non-root Dockerfile with pinned versions and `.dockerignore`.
- Sends traces to M13 per LLM/tool call.
