# 0006: Retrieval diagnosis for the all-abstained eval ideas

Status: Investigation (no change kept) - M6 owner to decide the next step
Date: 2026-12-06

**Question:** Many labelled ideas (l12, l13, l20, l27, l28, l31, l32, ...) got all six dimensions
abstained. Was retrieval the cause: query construction, the TF-IDF/embedding setup, a similarity cutoff,
or the KB snapshot lacking relevant cards?

**What could be reproduced:** The production retrieval output for those runs is not recoverable here: the
real KB snapshot is not in this environment, the Qdrant volume is empty and the eval runs left no traces.
The real `HybridBackend._keyword` code was run instead over the 252 unique real KB chunks embedded in the
fine-tuning dataset (plus the 12-card committed fixture). This shows the mechanism on real card text, not
the production result. The vector path could not be exercised (no sentence-transformers, no Qdrant data).

**Findings:**
- Retrieval was not empty: the evidence gate passed on those runs (>= 3 sources, >= 2 platforms) and
  confidence 0.3 implies n_sources >= 5. The scorer found the returned items useless.
- Query construction: M3 sends ONE query (the whole idea text) and shares the same 10 cards with all six
  scorers.
- Keyword scoring: `_tokens` keeps stopwords, keeps punctuation (`patients'`, `templates,`), has no
  stemming (`matches` != `matching`, `student` != `students`) and no IDF, so common words decide the
  ranking. `rerank()` exists but is never called by `search()`.
- No similarity cutoff exists in this path (only overlap > 0), so a cutoff is not the cause.
- Snapshot content: for l27 and l28 the top card was highly relevant (overlap 0.54 and 0.46) yet every
  dimension still abstained, so a missing corpus cannot explain those: the scorer's conservative
  abstention (documented in jobs/finetune/README.md) is a second, independent cause. For l11/l12/l13/l20
  the top hits matched only generic words (0.15-0.39, e.g. `and`, `for`, `that`, `tool`).
- M6i indexes only the card `summary`; `problem`, `customer` and `niche_tags` never reach retrieval.
- `services/tools` is not implicated: it is only used by deep search, which needs fewer than 3 distinct sources.

**Fix attempt (measured, reverted):** Stopword filtering + plural stemming + IDF-weighted ranking (plain
overlap kept as tie-breaker) in `services/kb/src/search.py`. On a proxy (60 finetune ideas -> their real
evidence chunks among the 252) recall@5 rose 0.370 -> 0.577. But the 24-query retrieval gate fell 1.000 ->
0.729 (baseline 0.95), so the change was reverted and the gate is green again (1.000, 39 tests pass).
The gate is saturated at 1.000 - it cannot show an improvement - and several expected sets pin irrelevant
cards (q09 "household expense splitter" expects Study Buddy and Plant ID), so it locks in the old ranking.

**Next step (needs the M6 owner):** review the gate's expected sets, then land the ranking change and
re-measure. Separately: per-dimension queries in M3 (one evidence set per scorer), and index more card
fields in M6i.

**Not measured:** the end-to-end effect. The GGUF (release asset `m10-scorer-v1`), llama.cpp, the KB
snapshot and the scorer stack are not available here; 37 ideas x 6 dimensions = 222 answers at 11-22 s on
CPU would be 41-81 minutes of inference even if they were.

**AI use:** Investigated and measured with OpenCode (Sisyphus).
