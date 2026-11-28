# Labelled set (shared: both members label)

One JSON object per line in `ideas.jsonl`, used only for tuning and measuring verdicts, never for training M10:

```json
{"id": "l01", "idea_text": "...", "profile": {"user_id": "eval", "hours_per_week": 10, "weeks_available": 12, "team_size": 2, "goal": "portfolio"}, "human_verdict": "GO", "labelled_by": "taimoor+bajwa", "injection": false, "clarification": "optional answer if the system asks"}
```

Label independently, compare, resolve differences, and record who labelled what. Include clear GOs, clear NO-GOs, borderline, thin-evidence and a few injection cases (`"injection": true`).
