# Screenshots

Every image is from the real system. Terminal images are the exact output of the command shown in them (rendered to PNG).

- `01-ruleset-main.png`: Branch protection on `main`: pull request, one approving review and green checks are required.
- `02-pr15-checks.png`: A pull request with the required checks (lint, tests, docker start check) passing.
- `02b-pr15-review.png`: The required review on the same pull request.
- `05-conflict-01-pr39-timeline.png`: Merge-conflict demo, PR #39: both of us edited the README status table.
- `05-conflict-02-conflict-markers.png`: The conflict markers, as Git produced them.
- `05-conflict-03-merge-commit.png`: The resolving merge commit (b0d3159), with two parents.
- `03-actions-green.png`: A green GitHub Actions run.
- `04-actions-failing.png`: A failing GitHub Actions run (a broken test), which blocks the merge.
- `40-jenkins-jobs.png`: Jenkins, configured as code, with the pipeline job.
- `41-jenkins-green-stages.png`: A green Jenkins run: checkout, build, push, deploy, smoke test, eval.
- `41-jenkins-green-summary.png`: Summary of the green run.
- `42-jenkins-fail-rollout-stages.png`: A failing run: the rollout did not become ready, so the release was rolled back.
- `43-jenkins-fail-smoke-stages.png`: A failing run: the smoke test failed after deploy and the release was rolled back.
- `44-jenkins-fail-console.png`: Console output of the failed run, showing the rollback.
- `30-k8s-pods.png`: All pods Running in real mode (16 services plus Postgres, Redis and Qdrant), with the image tag of each deployment.
- `31-k8s-top.png`: CPU and memory per container (`kubectl top`), used to set requests and limits.
- `33-rollout-and-rollback.png`: Rollout of a bad image: the new pod fails to pull, the old pods keep serving (maxUnavailable 0), and `rollout undo` restores the previous version.
- `32-networkpolicy-test.png`: NetworkPolicy test: the same request is blocked from an ordinary pod and allowed from M5 (`app: tools`).
- `50-retrieval-result.png`: Live M6 search over 2,472 real cards (keyword and vector search fused), with the KB stats.
- `51-finetune-comparison.png`: Base vs fine-tuned scorer on 72 held-out pairs (from `jobs/finetune/results/results.json`).
- `10-ui-login.png`: The web UI: log in.
- `11-ui-profile.png`: Profile: skills, interests, hours, weeks, team size, compute and goal (saved as version 1).
- `12-ui-live-progress-and-question.png`: A run in progress: each agent step is shown as it happens.
- `18-ui-history-compare.png`: History and compare: the same idea run twice, before deep search (INSUFFICIENT EVIDENCE, every dimension abstained) and after (NO-GO, every dimension scored with citations).
- `13-ui-verdict-card.png`: A real verdict card: PIVOT, score 60.0, confidence 86%, all four gates passed, six scores with weights, confidence and the evidence ids they cite, and what would make it GO.
- `14-ui-challenge.png`: After pressing Challenge on Demand & pain: the critic could not confirm the claim, so the score dropped by 0.5 and its confidence by 0.1 (overall 60.0 → 58.5), and the what-if list was recomputed.
- `15a-ui-what-would-make-go.png`: "What would make this GO?": the smallest changes that move the score to at least T_go, each with its predicted score.
- `15b-ui-whatif-version-2.png`: Applying a change re-ran the scorers and the engine as version 2. The prediction was 73.0 (GO), but the re-scored version 2 came out at 54.0 (PIVOT): the new evidence did not support the hoped-for scores.
- `17-ui-insufficient-evidence.png`: INSUFFICIENT EVIDENCE: for a very niche idea every scorer abstained, the card says what is missing and the gates it could not check, and gives no score.
- `20-agentops-dashboard.png`: The M13 dashboard over every run this week (including early stub-mode runs and the slow CPU runs, whose 300 s timeouts show in the p95 latencies).
- `21-agentops-trace.png`: The trace of the PIVOT run above: evidence search and deep search, four scorers on the GPU-served model, the verdict engine, the skeptic and the challenge.
- `22-agentops-drift.png`: The drift report: the verdict mix this week, KB card counts per source and freshness.
