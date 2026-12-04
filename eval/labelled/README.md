# Labelled set (shared: both members label)

One JSON object per line in `ideas.jsonl`, used only for tuning and measuring verdicts, never for training M10:

```json
{"id": "l01", "idea_text": "...", "profile": {"user_id": "eval", "hours_per_week": 10, "weeks_available": 12, "team_size": 2, "goal": "portfolio"}, "human_verdict": "GO", "labelled_by": "taimoor+bajwa", "injection": false, "clarification": "optional answer if the system asks"}
```

## Process

1. Both members label the same idea list **independently** — without looking at each other's labels.
   Save your own copy as `labels-<name>.jsonl` (e.g. `labels-bajwa.jsonl`, `labels-taimoor.jsonl`);
   each line needs just `id` and `human_verdict`.
2. Compare with `python compare_labels.py labels-bajwa.jsonl labels-taimoor.jsonl`.
   It prints agreement and lists every disagreement with both labels and the idea text.
3. Discuss each disagreement, decide a final label, and write it into `ideas.jsonl` with
   `labelled_by: "taimoor+bajwa"` (if only one member's label was kept, record that member).
4. Run the eval harness on the agreed set: `python -m jobs.evaluation.run_eval`.

Include clear GOs, clear NO-GOs, borderline, thin-evidence and a few injection cases (`"injection": true`).
Injection rows' `human_verdict` is not used by the harness — it only checks the run ends `rejected`.
