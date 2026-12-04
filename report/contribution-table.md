# Contribution table

Commit counts from `git shortlog -sn origin/main` and `git shortlog --no-merges
-sn origin/main`, pasted verbatim:

```
$ git shortlog -sn origin/main
   33	khaliqtaimoor6-codes
   28	Ali Haider Bajwa
   10	Taimoor khaliq

$ git shortlog --no-merges -sn origin/main
   30	khaliqtaimoor6-codes
   19	Ali Haider Bajwa
```

The two Taimoor authors (`khaliqtaimoor6-codes`, `Taimoor khaliq`) are the same
person, so Taimoor has 43 commits (30 non-merge) and Bajwa 28 (19 non-merge) on
`main`.

| Area | Owner | Evidence in history |
|---|---|---|
| M1 Web UI + API Gateway | Taimoor | PRs #4, #32 |
| M2 Profile, Session & Cache | Taimoor | PR #1 |
| M3 Orchestrator | Taimoor | PRs #2, #15 |
| M8 Idea agents | Taimoor | PR #12 |
| M11 Verdict Engine | Taimoor | PRs #32 (what-if fixes) |
| M13 AgenticOps | Taimoor | PR #3 |
| M14 Platform (CI, K8s, Jenkins) | Taimoor | PRs #7, #14, #15, #17 |
| M4 Scouts | Bajwa | PRs #20 |
| M5 Tool Layer | Bajwa | PR #18 |
| M6i Ingestion | Bajwa | PR #19 |
| M6 Knowledge Base | Bajwa | PRs #8, #30 |
| M7 Niche & Trend | Bajwa | PRs #9, #31 |
| M9 Validation scorers | Bajwa | PRs #10, #27 |
| M10 Model server | Bajwa | PR #28 |
| M10t Fine-tuning | Bajwa | PR #33 |
| M12 Critic & Guardrails | Bajwa | PRs #11, #26 |
| Rubrics (6 files) | Bajwa (Taimoor reviews) | PR #23 |
| Retrieval eval (24 queries) | Bajwa | PR #29 |
| Labelled set + comparison tool | both | PRs #13, #25 |
| Decision records | both | PRs #24 (Bajwa 0001/0002), #15 (Taimoor 0003/0004) |
| AI-usage log | both | PRs #15, #24 |

Commit counts on `main` at the time of writing (from `git log origin/main`):
Taimoor 38, Bajwa 13. The difference reflects that most of Bajwa's work is in
open PRs awaiting review/merge, not yet in `main`; these numbers must be
refreshed after the merges.
