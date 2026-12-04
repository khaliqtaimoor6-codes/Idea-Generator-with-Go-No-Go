# Retrieval eval (quality gate)

24 hand-written queries with expected cards in `queries.jsonl` (card ids from
the committed M6i snapshot in `eval/fixtures/ingested_cards.jsonl`).

`test_retrieval.py` is CI's retrieval quality gate. It builds M6's **real**
`HybridBackend` over that snapshot with a fake embedder and an empty-Qdrant
transport, and calls M6's `/search` via `TestClient` — so it exercises the real
keyword path, `fuse()` and `rerank()`, not a keyword scorer written inside the
test. Set `KB_URL` to test a live KB over HTTP instead.

**Measured overall recall@5: 1.00** on the 24 queries. `RECALL_AT5_BASELINE`
defaults to **0.95**, just under the measured number. Any change to M6's search
that lowers recall below 0.95 fails CI.

Run locally:

```bash
pytest eval/retrieval -q -s   # prints the measured recall
```

Never train M10 on these queries or their expected cards — they are only for
measuring retrieval.
