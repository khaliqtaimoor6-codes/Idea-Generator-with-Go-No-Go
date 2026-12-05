# Knowledge base (M6)

The knowledge base turns public items into searchable evidence. The pipeline is
M5 Tool Layer (the single internet exit) → M4 Scouts → M6i Ingestion → M6 KB.

**Ingestion.** M6i accepts scout items shaped as `{name, summary, url, source}`. It
dedupes by exact URL and near-duplicate name (`SequenceMatcher` ≥ 0.85), assigns a
stable `card_id`, writes chunks that keep the `card_id`, and persists cards and
chunks to a snapshot. Evidence ids are `<card_id>#c<n>`, which every score and
claim must cite. Persistence matters: a restart must not re-ingest the same items.
Cards are `contracts.IdeaCard` so the schema is shared with the rest of the system.

**Retrieval.** M6 `POST /search` reads the card/chunk snapshot written by M6i and
scores two rankings: a keyword overlap over the chunk text and a vector search
against Qdrant using a sentence-transformer embedding baked into the image (no
internet needed in the cluster). The two rankings are fused with reciprocal-rank
fusion and the top candidates are reranked by lexical overlap. Filters cover
niche, source and date (`since`). `STUB_MODE=true` returns fixed fixtures from 3+
platforms so the evidence gate (3+ sources on 2+ platforms) can pass before real
data exists.

**Quality gate.** `eval/retrieval/queries.jsonl` holds 24 hand-written queries with
expected cards. `test_retrieval.py` is a CI gate on recall@5, driven by
`RECALL_AT5_BASELINE`; the baseline is raised as retrieval improves. Until the real
KB is ingested the gate uses a deterministic keyword scorer over fixture cards.

**Drift.** `GET /stats` reports card counts, per-source counts, niche coverage and
freshness for M13's drift report. `last_ingestion` is derived from the snapshot
file's modification time — it changes only when ingestion writes the KB, so M2's
verdict cache is invalidated on real data changes, not on every request.

**Deep search.** With `deep=true` (the orchestrator sets it for every run), `/search`
first picks the 5 most specific words of the idea (rare in the KB, early in the text),
asks M4 Scouts to search GitHub, Hacker News (Algolia) and StackExchange for them, sends
the results through M6i, reloads the snapshot and embeds only the new chunks. This is what
makes the evidence match the idea instead of whatever the nightly scrape happened to find.

**Built:** the real KB holds 2,472 cards (StackExchange 999, GitHub 984, Hacker News 489;
28 near-duplicates removed), all embedded in Qdrant, and grows with each deep search.
