# Idea Generator with Go / No-Go

CS4032 semester project. This is a multi-agent system that suggests project ideas to a student and
gives each one a **GO / PIVOT / NO-GO / INSUFFICIENT EVIDENCE** verdict. Every verdict is backed by evidence.

- Team plan, module ownership and working agreement: [docs/PLAN.md](docs/PLAN.md)
- Decision records: `docs/decisions/` · AI-usage log: [docs/ai-usage-log.md](docs/ai-usage-log.md)

## Status

| Module | Owner | State |
|---|---|---|
| `libs/contracts`: shared JSON schemas (Guide §2) | both | v0.1.0 |
| M11 Verdict Engine (`services/verdict`) | Taimoor | gates, score, confidence, sensitivity, what-if, challenge; 27 tests |
| M2 Profile, Session & Cache (`services/profile`) | Taimoor | users, versioned profiles, ideas + versions, verdicts, runs, approvals, conversations; Redis cache with versioned keys; Alembic migrations; 18 tests |
| M3 Orchestrator (`services/orchestrator`) | Taimoor | Validate + Discover state machines, 4 parallel scorers, retries/timeouts, budgets with approval, clarifying questions, step reuse for what-if, SSE events, traces for every decision; 23 tests |
| Other modules | see plan | not started |

## Run locally

```bash
python -m venv .venv
.venv/Scripts/activate            # Windows (Linux/macOS: source .venv/bin/activate)
pip install -r requirements-dev.txt
ruff check .
cd services/verdict && mypy --ignore-missing-imports src && pytest -q
cd ../profile && mypy --ignore-missing-imports src && pytest -q
cd ../orchestrator && mypy --ignore-missing-imports src && pytest -q
alembic upgrade head              # M2 schema (uses APP_DATABASE_URL)
uvicorn src.main:app --reload     # http://localhost:8000/docs
```

Docker (run from the repo root):

```bash
docker build -f services/verdict/Dockerfile -t verdict:dev .
docker run -p 8000:8000 verdict:dev
```

## Verdict rules

The verdict rules live in [config/verdict.json](config/verdict.json): weights per goal, T_go, T_no, the floor,
the confidence minimum and the sensitivity deltas. On Kubernetes this file is mounted from a ConfigMap. Change the
values there, never in code.
