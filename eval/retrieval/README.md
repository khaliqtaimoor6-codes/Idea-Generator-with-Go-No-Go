# Retrieval eval (quality gate)

24 hand-written queries with expected cards in `queries.jsonl`. `test_retrieval.py`
is CI's retrieval quality gate: it checks recall@5 stays at or above
`RECALL_AT5_BASELINE` (default `0.0`; raise it as retrieval improves).

Before the real KB is ingested the test uses a deterministic keyword scorer over
fixture cards, so the gate always runs. After ingestion, point it at M6 `/search`
by setting `KB_URL` and update the scorer in `test_retrieval.py` to call the real
endpoint.

Run locally:

```bash
pytest eval/retrieval -q
RECALL_AT5_BASELINE=0.6 pytest eval/retrieval -q
```

Never train M10 on these queries or their expected cards — they are only for
measuring retrieval.
