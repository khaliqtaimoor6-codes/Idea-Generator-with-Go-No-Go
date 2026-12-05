# Idea Generator with Go / No-Go

CS4032 semester project. This is a multi-agent system that suggests project ideas to a student and
gives each one a **GO / PIVOT / NO-GO / INSUFFICIENT EVIDENCE** verdict. Every verdict is backed by evidence.

- Team plan, module ownership and working agreement: [docs/PLAN.md](docs/PLAN.md)
- Decision records: `docs/decisions/` · AI-usage log: [docs/ai-usage-log.md](docs/ai-usage-log.md)

## Status

| Module | Owner | State |
|---|---|---|
| `libs/contracts`: shared JSON schemas (Guide §2) | both | v0.1.0 |
| M11 Verdict Engine (`services/verdict`) | Taimoor | gates, score, confidence, sensitivity, what-if, challenge |
| M2 Profile, Session & Cache (`services/profile`) | Taimoor | users, versioned profiles, ideas + versions, verdicts, runs, approvals, conversations; Redis cache with versioned keys; Alembic migrations |
| M3 Orchestrator (`services/orchestrator`) | Taimoor | Validate + Discover state machines, 4 parallel scorers, retries/timeouts, budgets with approval, clarifying questions, step reuse for what-if, SSE events, traces for every decision |
| M13 AgenticOps (`services/agentops`, `jobs/evaluation`, `services/orchestrator/src/replay.py`) | Taimoor | trace store (JSONL volume), dashboard + Prometheus metrics, rubric/prompt registry with version-bump check, drift report, replay command, evaluation harness |
| M1 API Gateway (`services/gateway`) | Taimoor | JWT login, per-user/IP rate limits, strict input validation, ownership checks, SSE relay, the only public entrance |
| M1 Web UI (`services/ui`) | Taimoor | Preact + Vite: login, profile, validate, live agent progress with approval/question prompts, verdict card with challenge and what-if, discover, history + compare; API address set at runtime |
| M14 Platform (`k8s/`, `Jenkinsfile`, `scripts/`, `docker-compose.yml`) | Taimoor | Kustomize manifests for the data stores and six services, default-deny NetworkPolicy (only M5 reaches the internet), Ingress, HPA, Jenkins pipeline (build, push, deploy, smoke, nightly eval), rollback, CI manifest validation |
| M8 Idea Generator agents (`services/ideation`, `prompts/`) | Taimoor | Gap Analyst (M7 gaps + M6 evidence), Ideator and Skeptic on Claude via structured outputs; invented evidence ids removed; versioned prompts in the registry; STUB_MODE without a model |
| M4 Scout agents (`services/scouts`) | Bajwa | HN, GitHub and StackExchange softwarerecs; rate-limited, backoff, dedup, STUB_MODE for dev; tests with mocked HTTP |
| M5 Tools (`services/tools`) | Bajwa | The only service with internet access: POST /fetch with allow-list, rate limit, robots.txt, cache and back-off; /anthropic passthrough; STUB_MODE |
| M6i Ingestion (`services/m6i`) | Bajwa | Raw → normalized cards, EvidenceRefs, sentence-transformers embeddings; STUB_MODE with local model |
| M6 Knowledge Base (`services/kb`) | Bajwa | Hybrid search: keyword match over the M6i snapshot + Qdrant vector search, RRF fusion and a word-overlap rerank; STUB_MODE |
| M7 Niche Clustering (`services/niche`) | Bajwa | sklearn TF-IDF + agglomerative clustering, 16-card fixture test, STUB_MODE |
| M9 Validators (`services/validators`) | Bajwa | 4 scorers over 6 dimensions; call M10 per dimension, pass profile + evidence quotes, keep model's cited IDs, extra fields from model JSON; 503 → abstain |
| M10 Model Server (`services/model-server`) | Bajwa (service), Taimoor (llama.cpp backend, #37) | llama.cpp (Qwen2.5-1.5B QLoRA q8_0 GGUF), citation checking → abstention, retry + hosted fallback, STUB_MODE |
| M10t Fine-tuning (`jobs/finetune`) | Taimoor | Qwen2.5-1.5B QLoRA scorer: 60 ideas, 360 hand-checked labels, Colab training; MAE 1.87 -> 0.98, real evidence ids 22% -> 87%; q8_0 GGUF in release `m10-scorer-v1` |
| M12 Critic (`services/critic`) | Bajwa | Guardrails that check each verdict against the evidence and rubric; STUB_MODE |
| Retrieval Eval (`eval/retrieval`) | Bajwa | 24 hand-written queries, M6's real HybridBackend in CI, recall@5 gate (baseline 0.95, measured 1.00) |

## Run locally

```bash
python -m venv .venv
.venv/Scripts/activate            # Windows (Linux/macOS: source .venv/bin/activate)
pip install -r requirements-dev.txt
ruff check .
cd services/verdict && mypy --ignore-missing-imports src && pytest -q
cd ../profile && mypy --ignore-missing-imports src && pytest -q
cd ../orchestrator && mypy --ignore-missing-imports src && pytest -q
cd ../agentops && mypy --ignore-missing-imports src && pytest -q
cd ../gateway && mypy --ignore-missing-imports src && pytest -q
cd ../.. && pytest -q jobs/evaluation/tests
cd services/ui && npm ci && npm run typecheck && npm test   # UI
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

## AgenticOps commands

```bash
# replay a stored run with its recorded tool results (no module called, no cost)
cd services/orchestrator && python -m src.replay <run_id> --agentops http://<agentops>
# evaluation on the labelled set; exits 1 on regression against the baseline
python jobs/evaluation/run_eval.py --orchestrator http://<orchestrator> --agentops http://<agentops>
# rubric/prompt registry: write the lock after a version bump, CI runs --check
cd services/agentops && python -m src.registry --root ../.. --update
```

## UI runtime configuration

The UI image reads `API_BASE_URL` when the container starts and writes `/config.js`, so one image works
in every cluster (default `/api`, served by the gateway behind the same ingress). Local dev:
`cd services/ui && GATEWAY_URL=http://localhost:8080 npm run dev`.

## Deploy

Local development: `docker compose up --build` (fill `.env` first). The deployment target is Kubernetes:
see [k8s/README.md](k8s/README.md) for k3d and [jenkins/README.md](jenkins/README.md) for the pipeline.
