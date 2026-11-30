# M6 Knowledge Base (KB)

Hybrid search service: Postgres full-text + Qdrant vector search with reranker,
filters by niche/source/since, plus `/stats` for M13 drift reporting.

## Endpoints

- `GET /health` — `{"status": "ok"}`
- `GET /ready` — `{"status": "ready", "stub_mode": true}`
- `POST /search` — returns `SearchResponse` with `EvidenceItem`s (C1 contract)
- `GET /stats` — KB stats for drift report (C2 contract)

## Config

All configuration comes from environment variables:

- `STUB_MODE` (default `true`): return fixture data.
- `SERVICE_NAME` (default `kb`).
- `SERVICE_VERSION` (default `0.1.0`).
- `PG_DSN` — Postgres connection string for full-text search.
- `QDRANT_URL` — Qdrant vector store URL.
- `RERANK_THRESHOLD` (default `0.7`).
- `EMBEDDING_MODEL` (default `all-MiniLM-L6-v2`).

## CI

Added to the `docker-build` matrix and `test` job in
`.github/workflows/pr-checks.yml`.

## k8s

Deployed as `services/kb` Deployment; ConfigMap holds env vars; Postgres/Qdrant
are separate datastore services defined in `k8s/base/datastores.yaml`.

## Definition of done

- Contract endpoints match CONTRACTS.md; responses validate against
  `libs/contracts`.
- `/health` and `/ready` work; config from env vars (no localhost in image).
- Unit + behaviour tests run in CI.
- Multi-stage, non-root Dockerfile with pinned versions and `.dockerignore`.
- Sends traces to M13 per LLM/tool call.
