# AI-usage log

| Date | Member | Tool | What we asked for | What we changed | Why |
|---|---|---|---|---|---|
| 2026-11-28 | Taimoor | Claude Code | Plan and work split | _Taimoor to fill_ | Keep the two halves independent |
| 2026-11-28 | Taimoor | Claude Code | Scaffold, contracts, M11 verdict engine (written by AI) | _Taimoor to fill_ | Rules tested before real scores exist |
| 2026-11-28 | Taimoor | Claude Code | M2, M3, M13, M1 gateway and UI (written by AI) | _Taimoor to fill_ | Control plane |
| 2026-11-28 | Taimoor | Claude Code | M14 manifests, scripts, Jenkinsfile, CI (written by AI) | _Taimoor to fill_ | Platform |
| 2026-11-28 | Taimoor | Claude Code | M8 agents and prompts (written by AI) | _Taimoor to fill_ | Discover |
| 2026-11-28 to 29 | Taimoor | Claude Code | Draft PR reviews (stubs, labelled set), posted from Taimoor's account | _Taimoor to fill_ | Cross-review |
| 2026-11-30 | Taimoor | Claude Code | Container start check; audit of merged modules; fixes; k3d deployment (PRs 14 and 15) | _Taimoor to fill_ | AI-written code had passed its own tests but had real bugs |
| 2026-11-30 | Taimoor | Claude Code | Drafts of decision records 0003 and 0004 | _Taimoor to fill_ | Course requirement |
| 2026-12-04 | Taimoor | Claude Code | M10t: 60 training idea texts, draft labels for all 360 (idea, dimension) pairs, labelling sheet, dataset builder and Colab QLoRA notebook (written by AI) | Reviewed all 60 ideas and their 360 draft scores in the sheet and confirmed each idea; no score was changed | No API key for hosted label drafting; the course asks for AI-drafted labels with 60+ checked by a person |
| 2026-12-01 | Taimoor | Claude Code | Jenkins as code, release rollback, this log's first draft | _Taimoor to fill_ | Delivery pipeline |
| 2026-12-01 | Bajwa | Claude Code | Draft the six rubric YAML files with anchors for every score 0–5 and examples | Wrote rubrics/demand_pain, competition, differentiation, feasibility, risk, learning; checked each against CONTRACTS.md and the registry format before accepting | Rubric structure is mechanical but long; needed consistent dimension/version fields so M13's registry check passes |
| 2026-12-01 | Bajwa | Claude Code | Draft decision records for four scorers vs six and hybrid search with rerank | Wrote docs/decisions/0001 and 0002 in the repo template; verified the scorer grouping against CONTRACTS.md C4 and M3's SCORERS map | Course requires ≥3 records; these two are Bajwa's assigned decisions |
| 2026-12-01 | Bajwa | Claude Code | Scaffold stub services M5/M4/M6i/M6/M7 with CI and requirements entries | Generated FastAPI stubs, Dockerfiles and unit tests; then ran ruff, mypy and pytest locally and fixed every error (unused imports, dict typing, test-ordering state leaks) | Stubs unblock Taimoor's end-to-end k3d deploy; local checks catch issues before CI |
| 2026-12-01 | Bajwa | Claude Code | Draft the 40-idea labelled set and address Taimoor's review notes | Wrote eval/labelled/ideas.jsonl (41 rows after adding the same-idea/different-student pair); replaced crowded "thin-evidence" ideas with genuinely niche ones; kept injection rows | Shared labelling set for verdict tuning; independent labels must be filled in without seeing the other member's |
