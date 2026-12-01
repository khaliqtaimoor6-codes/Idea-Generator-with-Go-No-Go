# 0001: Four scorers for six dimensions

| | |
|---|---|
| **Status** | Proposed |
| **Owner** | Bajwa |
| **Date** | 2026-12-01 |

**Context:** The verdict engine grades six dimensions — demand_pain, competition, differentiation,
feasibility, risk, learning — but each 0–5 score must cite evidence ids and name the rubric version,
and M3 calls the four scorers in parallel under a per-run cost budget.

**Options:** (1) one scorer per dimension (six services); (2) one monolithic scorer for all six;
(3) four scorers grouping dimensions that are graded from the same evidence: demand → demand_pain,
competition → competition + differentiation, feasibility → feasibility + learning, risk → risk.

**Decision:** (3). Four scorers, each owning one or two dimensions, called in parallel by M3.

**Why:** Competition and differentiation are judged from the same competitor evidence (a duplicate
product lowers both), and feasibility and learning are judged from the same student profile (hours,
skills, team). Splitting them would fetch the same evidence twice and risk contradictory scores; a
single monolithic scorer would put six LLM calls on one timeout path. Four calls balance parallelism
against coherence. Each scorer returns only its owned dimensions; M3 filters out any other dimension
it receives.

**Cost:** Two scorers return two dimensions each, so their output schema has a list rather than a single
score, and M3's `SCORERS` map must stay in sync with the rubric files. A scorer that fails makes both
of its dimensions abstain, not one.

**AI use:** Claude Code drafted the record; I checked the dimension grouping against CONTRACTS.md C4
and M3's SCORERS map before accepting it.
