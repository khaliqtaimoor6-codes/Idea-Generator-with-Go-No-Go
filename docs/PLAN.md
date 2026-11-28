# Idea Generator with Go / No-Go: Team Plan

CS4032 Software Construction and Development, semester project.
Team: **Taimoor** (working with Claude Code / OpenCode) and **Bajwa**.

> This file belongs in the repo at `docs/PLAN.md`. Update it through PRs like any other code.

---

## 1. How we split the work

We split the system along its one natural seam: **where the data comes from** vs. **what we do with it**.
Each person owns whole modules (code, tests, Dockerfile, k8s manifest, report section). Nobody shares a module.

| | **Bajwa: Data & Intelligence plane** | **Taimoor: Product & Control plane** |
|---|---|---|
| Modules | M4 Scouts, M5 Tool Layer, M6i Ingestion, M6 Knowledge Base (RAG), M7 Niche & Trend, M9 Validation scorers, M10 Scoring model server, M10t Fine-tuning, M12 Critic & Guardrails | M1 Web UI + API Gateway, M2 Profile/Session/Cache, M3 Orchestrator, M8 Idea Generator agents, M11 Verdict Engine, M13 AgenticOps, M14 Platform (CI, Jenkins, K8s base) |
| In one line | Gets public data in, turns it into searchable evidence, and turns evidence into **scores**, then checks claims against evidence | Takes a user request, runs the workflows, turns scores into a **verdict** by rules, shows it, and ships/monitors everything |
| Owns data store | `kb` Postgres database + vector store | `app` Postgres database + Redis |
| Report sections | Knowledge base, Fine-tuning, Critic/guardrails | Architecture, Verdict design, AgenticOps, Platform |

**Why this split keeps us out of each other's way**

- The only flow between the two halves is **6 HTTP calls** (Section 2). Everything else stays on one side.
- Bajwa's work is mostly offline and batch-shaped (fetch → ingest → index → train). Taimoor's is mostly online and request-shaped (UI → orchestrator → verdict). They have different rhythms, so they rarely block each other.
- Each person has their own database, so there are no shared tables and no migration clashes.
- M11 (the verdict engine) is pure code that takes six score JSONs. Taimoor can finish and unit-test it before a single real score exists.
- M9/M10 (scorers) only need rubric files and evidence. Bajwa can finish them before the orchestrator exists.

**Load balance.** Bajwa has more modules but several are small and form one pipeline (M4 → M5 → M6i). Taimoor has fewer but heavier ones (UI, orchestrator, platform, AgenticOps) and is using AI coding tools.

---

## 2. Contracts: the only places the two halves meet

Contracts are **frozen before feature work starts**. Until then either of us can change them. After that a change needs:
a PR labelled `contract-change`, a version bump in `libs/contracts`, updated fixtures, and **approval from both**.

| # | Provider (owner) | Endpoint | Consumer | Payload (Guide §2) |
|---|---|---|---|---|
| C1 | M6 (Bajwa) | `POST /search` | M3, M8 (Taimoor) | query + filters → ranked `EvidenceItem[]` |
| C2 | M6 (Bajwa) | `GET /stats` | M13 drift report (Taimoor) | freshness, niche coverage, card counts |
| C3 | M7 (Bajwa) | `GET /niches`, `GET /gaps` | M8 (Taimoor) | niche list with trend, gap list with evidence ids |
| C4 | M9 (Bajwa) | `POST /score-idea` | M3 (Taimoor) | idea + profile + evidence → six `DimensionScore` |
| C5 | M12 (Bajwa) | `POST /check`, `POST /rail` | M3, M8 (Taimoor) | claims + evidence ids → supported/unsupported per claim; input text → allow/block |
| C6 | M13 (Taimoor) | `POST /trace` (via `libs/tracing`) | every service (both) | `TraceRecord` |

Everything else is internal to one owner (for example M4 → M5 `/fetch` and M10 `/score` are Bajwa-only; M3 → M11 `/verdict` is Taimoor-only).

**What makes the contracts work**

1. **One schema package.** `libs/contracts/` holds Pydantic v2 models for every payload in the Guide (IdeaCard, Profile, EvidenceItem, DimensionScore, Verdict, TraceRecord, plus the request/response wrappers). A script exports JSON Schema to `contracts/schemas/`, and TypeScript types for the UI are generated from that. Both of us co-own it.
2. **Golden fixtures.** `contracts/fixtures/` has 3–5 real-looking examples per payload, including edge cases (thin evidence, injection text, abstaining scorer).
3. **Stub mode.** Every provider service starts with `STUB_MODE=true` and serves the fixtures. That means the consumer is never blocked by the provider.
4. **Contract tests in CI.** Providers check their real responses against the schema. Consumers run against the fixtures. If either breaks, the PR is red.

---

## 3. Tech choices (defaults; record a decision record if you change one)

| Concern | Choice | Owner |
|---|---|---|
| Services | Python 3.12, FastAPI, Pydantic v2, httpx, pytest | both |
| UI | React + Vite + TypeScript, Vitest + Testing Library, SSE for live progress | Taimoor |
| App DB | Postgres (`app` database) + Alembic migrations; Redis for cache | Taimoor |
| KB DB | Postgres (`kb` database) + Alembic; Qdrant as vector store | Bajwa |
| Retrieval | Hybrid search (Postgres full-text BM25-style + Qdrant dense), cross-encoder rerank (for example `bge-reranker-base`) | Bajwa |
| Embeddings | `bge-small-en-v1.5` or similar, run on CPU in the ingestion job | Bajwa |
| Sources | Hacker News Firebase API, GitHub REST API, YC directory (if robots.txt allows) or Product Hunt/Reddit official APIs | Bajwa |
| Fine-tuned model | Qwen2.5-1.5B-Instruct or Llama-3.2-1B/3B, QLoRA with Unsloth on Kaggle/Colab, merged, GGUF, served by llama.cpp behind a FastAPI wrapper | Bajwa |
| Hosted fallback / label drafting | One hosted LLM API (key in a k8s Secret) | Bajwa (scorers), Taimoor (ideation agents) |
| Orchestrator | A hand-written async state machine (explicit states, so it is easy to test). LangGraph is fine if we write a decision record for it | Taimoor |
| Local k8s | k3d (k3s has a built-in NetworkPolicy controller). **Prove NetworkPolicy works first**; switch to minikube + Calico if it doesn't | Taimoor |
| Registry | k3d local registry for deploys; GHCR optional | Taimoor |
| Monitoring | Prometheus + Grafana (kube-prometheus-stack), each service exposes `/metrics` | Taimoor |
| CI / CD | GitHub Actions on PRs, Jenkins in Docker for delivery and the nightly eval | Taimoor |

---

## 4. Repository layout and ownership

```
README.md                      Taimoor (Bajwa adds the KB/model sections)
docs/
  PLAN.md                      both
  decisions/                   both (each writes ≥ 2 decision records)
  ai-usage-log.md              both (each logs their own AI use)
  report/                      both (each writes their own sections)
libs/
  contracts/                   BOTH (changes need both approvals)
  tracing/                     Taimoor (trace client + /metrics helper used by all)
contracts/schemas, fixtures/   BOTH
services/
  gateway/ ui/ profile/        Taimoor   (M1, M2)
  orchestrator/ ideation/      Taimoor   (M3, M8)
  verdict/ agentops/           Taimoor   (M11, M13)
  scouts/ tools/               Bajwa     (M4, M5)
  kb/ niche/                   Bajwa     (M6, M7)
  validators/ model-server/    Bajwa     (M9, M10)
  critic/                      Bajwa     (M12)
jobs/
  ingestion/ finetune/         Bajwa     (M6i, M10t)
  evaluation/                  Taimoor   (M13 eval harness)
rubrics/                       Bajwa (both review: it feeds the verdict)
config/                        Taimoor (weights, thresholds, budgets)
eval/
  labelled/                    BOTH (labelled independently, see §7)
  retrieval/                   Bajwa (20+ hand-written queries + gate test)
  finetune/                    Bajwa
k8s/
  base/                        Taimoor (namespace, NetworkPolicy, ingress, Postgres, Redis, Qdrant)
  <module>/                    module owner (Deployment/CronJob/Service/ConfigMap)
.github/workflows/  Jenkinsfile  scripts/   Taimoor
docker-compose.yml             Taimoor (Bajwa adds his services)
```

`.github/CODEOWNERS` enforces this. A PR touching a path needs the owner's review:

```
/services/gateway/ /services/ui/ /services/profile/ /services/orchestrator/   @taimoor
/services/ideation/ /services/verdict/ /services/agentops/ /jobs/evaluation/   @taimoor
/.github/ /Jenkinsfile /k8s/base/ /config/ /libs/tracing/                      @taimoor
/services/scouts/ /services/tools/ /services/kb/ /services/niche/              @bajwa
/services/validators/ /services/model-server/ /services/critic/                @bajwa
/jobs/ingestion/ /jobs/finetune/ /rubrics/ /eval/retrieval/ /eval/finetune/    @bajwa
/libs/contracts/ /contracts/ /eval/labelled/                                   @taimoor @bajwa
```
(Replace the handles with your real GitHub usernames.)

Every service folder has the same shape, so either of us can find our way around the other's code:
```
services/<name>/
  src/{main.py, routes/, services/, repositories/, config.py}
  tests/{unit/, contract/}
  Dockerfile  .dockerignore  requirements.txt (pinned)  README.md
```
Every service has `/health`, `/ready` and `/metrics`, a multi-stage non-root image, is tagged with the commit SHA, and reads all config from env vars. No `localhost` is hard-coded in any image.

---

## 5. Working agreement (professional practices)

**Git**
- `main` is protected: no direct pushes, PRs only, all required checks green, **1 review from the other member**, linear history (squash merge).
- One GitHub issue per task, linked to its PR (`Closes #12`). Track them on a GitHub Projects board with columns Backlog / This week / In progress / Review / Done.
- Branches: `feat/m11-duplicate-gate`, `fix/m6-dedupe-url`, `chore/ci-trivy`. Short-lived: merge within 2–3 days.
- Conventional commits: `feat(verdict): add duplicate gate`, `test(scouts): add empty source case`.
- Keep PRs small (aim under ~400 changed lines). Use a PR template: what/why, how tested, screenshots, AI-assisted (y/n), contract change (y/n).
- Review turnaround: **within 24 hours**. The reviewer must actually run or read the code, because both of us must be able to explain the whole system.
- **Only commit inside your own modules.** If you need a change in the other person's module, open an issue for them. This keeps `git log` matching the contribution table.

**AI use (important for Taimoor's Claude/OpenCode workflow, and allowed for Bajwa too)**
- Every meaningful AI-generated change gets a line in `docs/ai-usage-log.md` (date, tool, what was asked, what you changed, why). Add an `AI-assisted: yes` line to the PR description.
- You are responsible for every line. Read it, test it, and be able to explain it.
- Never paste keys, `.env` contents or teammates' data into an AI tool.

**Secrets and config**
- `.env.example` with names only. Real values go in k8s Secrets and the Jenkins credential store, never in git. Add a `gitleaks` step in CI.

**Cadence**
- **Monday, 15 min:** plan the week and pick issues.
- **Thursday: integration day.** Run the full stack with stubs off, file bugs.
- **Saturday, 30 min:** walkthrough. Each person demos and explains their modules to the other (this is how we both learn the whole system for the viva).

---

## 6. Shared tasks (the course requires these, so they are done together on purpose)

| Task | How |
|---|---|
| Contracts and fixtures | Pair on them first, then change only by both approving a PR |
| Labelled set for verdict tuning | Label independently, compare, resolve; record who labelled what |
| Merge-conflict demo | Both branch from the same commit, both edit the same lines of `docs/PLAN.md` (for example the timeline table), open PRs, resolve in a PR, keep the screenshot |
| PR reviews | Every PR is reviewed by the other person |
| Decision records (≥ 3) | Suggested: (1) mapping six dimensions to four scorers, Bajwa; (2) hybrid search + rerank, Bajwa; (3) state machine vs LangGraph, Taimoor; (4) verdict threshold tuning, Taimoor |
| Contribution table | Fill it from `git log --author` and GitHub PR stats so it matches the history |

---

## 7. Definition of done and the evidence we must collect

A module is **done** when: the contract tests pass; unit tests run in CI; it has a Dockerfile and k8s manifest with probes, requests and limits; it emits traces and metrics; it has a README section; and the other member has reviewed it.

**Screenshot checklist (owner in brackets):**
- [T] Protected main + PR with required checks · [Both] merge-conflict PR
- [T] Green and failing GitHub Actions runs · [T] green and failing Jenkins runs
- [T] All pods running · [T] rollout + rollback · [T] NetworkPolicy test (fails from a non-M5 pod, works from M5)
- [T] UI: profile, Discover results, verdict card, challenge, what-if v2, INSUFFICIENT EVIDENCE
- [T] A trace, the dashboard, the drift report
- [B] Retrieval result · [B] fine-tuning comparison

---

## 8. Risks and fallbacks

| Risk | Fallback that keeps the other person unblocked |
|---|---|
| Fine-tuned model is late or poor | M9 already runs on the hosted fallback; M10 swaps in later behind the same `/score` |
| KB or scouts are late | M3/M8 keep running on `STUB_MODE` fixtures; snapshot data lets us demo without live sites |
| NetworkPolicy not enforced on the local cluster | Checked first; switch to minikube + Calico |
| Jenkins can't receive webhooks | SCM polling every 2 minutes (Guide §8.2) |
| One person falls behind | Rebalance at the Monday check-in by moving whole *issues*, never half a module |
| Contract churn | Frozen early; changes need both approvals and a version bump |
| Laptop resource limits on k8s | Use small models on CPU (GGUF), replicas = 1 except the gateway, measure and set limits |
