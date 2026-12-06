# 0005: Partial abstention scores the covered dimensions

Status: Proposed (Taimoor to review and accept)

**Context:** 0004 made any abstained dimension give INSUFFICIENT EVIDENCE. On the 37-idea labelled set the
system then predicted INSUFFICIENT EVIDENCE 21 times with only 5 correct: a single missing scorer threw away
five evidence-backed scores. Most abstentions were one dimension (often feasibility, "no effort estimate")
while the other five were scored with confidence 0.8.

**Options:** (1) keep 0004 unchanged; (2) count an abstained dimension as 0 or as a neutral 2.5; (3) score only
the covered dimensions with their weights renormalized, and abstain only when too little weight is covered.

**Decision:** (3). An abstained dimension is still never counted as a score. If less than `min_coverage`
(0.6, in `config/verdict.json`) of the weight has evidence-backed scores, or confidence is below the minimum,
the verdict stays INSUFFICIENT EVIDENCE and names the missing dimensions. Otherwise M11 scores the covered
dimensions with renormalized weights, records "Partial evidence: ... weights renormalized" in `reasons`, and
reports the renormalized weights. GO still requires every floored dimension to be known (a missing dimension
keeps the floor check failing), so partial evidence can never produce GO. Engine version is now m11@v3.

**Why:** The abstention itself is the useful information; discarding the other five scores is not. The floor
rule keeps the cautious half of 0004 where it matters (GO), while PIVOT/NO-GO can be stated when enough
weight is covered. The confidence value stays the diluted one, so an unknown dimension still lowers it.

**Measurement:** Re-scored the 37 saved verdict cards from `eval/results/eval-20261205T192403.json` through
the real `decide()` offline (the harness reproduces all 16 fully-scored cards exactly: same verdict, score
and confidence). Agreement 35.14% (13/37) -> 43.24% (16/37), false GO 0 -> 0, INSUFFICIENT EVIDENCE
predictions 21 -> 16 (still 5 correct). Re-running `tune_thresholds.py` on the re-scored cards found no
better threshold setting. Limits: n=37, the policy was chosen while looking at this set, and this is
offline re-scoring of saved scorer outputs, not a fresh end-to-end run - `run_eval.py` should confirm it
once the full stack is up.

**Cost:** One existing test changed meaning (`test_an_abstained_dimension_means_insufficient_evidence_not_a_zero`
was replaced by coverage-policy tests). The report must say 0004 is refined, not contradicted: full or
low-coverage abstention still gives INSUFFICIENT EVIDENCE.

**AI use:** Analysed, implemented and measured with OpenCode (Sisyphus); reviewed and accepted by the user.
