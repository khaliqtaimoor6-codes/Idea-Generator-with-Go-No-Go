# 0002: Hybrid keyword + vector search with reranking

| | |
|---|---|
| **Status** | Proposed |
| **Owner** | Bajwa |
| **Date** | 2026-12-01 |

**Context:** M6 must return the best evidence chunks for a free-text query, filtered by niche, source
and date. M3 charges the run for deep-search pages and M12 checks that every score cites a returned
evidence id, so low recall silently becomes INSUFFICIENT EVIDENCE downstream.

**Options:** (1) Postgres full-text only; (2) Qdrant vectors only; (3) retrieve with both, fuse the
rankings, then rerank the top candidates with a cross-encoder.

**Decision:** (3). Hybrid retrieval (keyword + vector) with a reranking step over the fused top-k.

**Why:** Keyword search handles exact product names and jargon ("QLoRA", "study partner") that an
embedding blurs; vectors handle paraphrases ("app to find classmates for a course") that full-text
misses. Neither alone is reliable on a mixed corpus of HN titles, GitHub READMEs and Reddit comments.
Reranking the fused candidates is cheaper than reranking the whole corpus and fixes the ordering that
fusion leaves ambiguous. We will measure recall@5 on 20 hand-written queries in `eval/retrieval/` and
make it a CI gate so a regression cannot merge.

**Cost:** One extra dependency (Qdrant) and a cross-encoder pass add latency and memory to M6; the
retrieval quality gate must be re-baselined whenever the embedding model or chunker changes. The stub
returns fixed fixtures, so end-to-end tests do not exercise real retrieval until ingestion is live.

**AI use:** Claude Code drafted the record and the retrieval-eval harness outline; I chose the 20
queries and will verify the measured recall myself before accepting.
