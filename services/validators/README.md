# M9 Validation Scorers

Stub service returning fixture dimension scores for `POST /score-idea` (contract C4 in
`CONTRACTS.md`). One scorer per request (`demand`, `competition`, `feasibility`, `risk`),
each owning its dimensions. Runs in `STUB_MODE=true` by default.

## Endpoints

- `GET /health` — `{"status": "ok"}`
- `GET /ready` — `{"status": "ready", "stub_mode": true}`
- `POST /score-idea` — returns `ScoreIdeaResponse` with dimension scores, each citing
  `evidence_ids` (a score without evidence_ids is an abstention per the contract).

## Scorer → dimension mapping

| scorer | dimensions |
|---|---|
| `demand` | `demand_pain` |
| `competition` | `competition`, `differentiation` |
| `feasibility` | `feasibility`, `learning` (+ `estimated_effort_hours`) |
| `risk` | `risk` (+ `risk_blocker`) |

## Config

All configuration comes from environment variables:

- `STUB_MODE` (default `true`): return fixture scores.
- `SERVICE_NAME` (default `validators`).
- `SERVICE_VERSION` (default `0.1.0`).

## CI

Added to the `docker` matrix and `test` job in `.github/workflows/pr-checks.yml`.
