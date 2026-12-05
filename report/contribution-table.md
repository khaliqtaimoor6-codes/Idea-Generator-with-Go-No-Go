# Contribution table

Commit counts from `git shortlog -sn origin/main` and `git shortlog --no-merges
-sn origin/main`, pasted verbatim:

```
$ git shortlog -sn origin/main
    81	Ali Haider Bajwa
    33	khaliqtaimoor6-codes
    17	Taimoor khaliq

$ git shortlog --no-merges -sn origin/main
    64	Ali Haider Bajwa
    30	khaliqtaimoor6-codes
     2	Taimoor khaliq
```

The two Taimoor authors (`khaliqtaimoor6-codes`, `Taimoor khaliq`) are the same
person, so Taimoor has 50 commits (32 non-merge) and Bajwa 81 (64 non-merge) on
`main`. Counts measure commits, not size: Bajwa works in many small commits per
PR, Taimoor in fewer, larger ones.

| Area | Owner | Evidence in history |
|---|---|---|
| M1 Web UI + API Gateway | Taimoor | PRs #4, #32 |
| M2 Profile, Session & Cache | Taimoor | PR #1 |
| M3 Orchestrator | Taimoor | PRs #2, #15 |
| M8 Idea agents | Taimoor | PR #12 |
| M11 Verdict Engine | Taimoor | PRs #15, #32, #35 |
| M13 AgenticOps | Taimoor | PR #3 |
| M14 Platform (CI, K8s, Jenkins) | Taimoor | PRs #7, #14, #15, #17 |
| M4 Scouts | Bajwa | PRs #20 |
| M5 Tool Layer | Bajwa | PR #18 |
| M6i Ingestion | Bajwa | PR #19 |
| M6 Knowledge Base | Bajwa | PRs #8, #30 |
| M7 Niche & Trend | Bajwa | PRs #9, #31 |
| M9 Validation scorers | Bajwa | PRs #10, #27 |
| M10 Model server | Bajwa | PR #28 |
| M10t Fine-tuning | Bajwa (data-prep, #33), Taimoor (labels, training, serving, #37) | PRs #33, #37 |
| M12 Critic & Guardrails | Bajwa | PRs #11, #26 |
| Rubrics (6 files) | Bajwa (Taimoor reviews) | PR #23 |
| Retrieval eval (24 queries) | Bajwa | PR #29 |
| Labelled set + comparison tool | both | PRs #13, #25 |
| Decision records | both | PRs #24 (Bajwa 0001/0002), #15 (Taimoor 0003/0004) |
| AI-usage log | both | PRs #15, #24 |
| README status table | both | PRs #38 (Taimoor), #39 (Bajwa) |
| Merge-conflict demo | both | PR #39: Bajwa resolved a real README conflict (merge commit b0d3159, `docs/conflict-demo/`) |

## Summary (Guide Section 11.2 template)

PR counts from `gh pr list --state all` (authors and reviewers as GitHub records them).

| Area | Malik Taimoor Khaliq (24i-3052) | Ali Haider Bajwa (24i-3102) |
|---|---|---|
| Modules owned | M1, M2, M3, M8, M11, M13, M14, M10t (labels, training, serving); report and docs | M4, M5, M6i, M6, M7, M9, M10, M12, M10t (data prep); rubrics; retrieval eval; labelled set |
| Pull requests authored / reviewed | 14 authored (13 merged, #40 open) / 24 reviewed | 26 authored (22 merged, 4 closed) / 11 reviewed |
| Approximate hours | ____ | ____ |

Signed:

Malik Taimoor Khaliq (24i-3052): ______________________  Ali Haider Bajwa (24i-3102): ______________________
