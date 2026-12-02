# Fine-tuning (M10t)

The scorer model starts on a hosted model and can later be replaced by a
fine-tuned 1–3B model behind the same M10 `/score` contract, so nothing in M3/M9
changes when it lands.

**Data.** `jobs/finetune/prepare.py` builds `(idea, evidence, dimension)`
examples from KB cards: one per (card, dimension), covering all six dimensions,
each citing `<card_id>#c<n>` evidence ids. It requires 300+ examples and records
a 60+ hand-check step. Labels are drafted with the hosted model, then reviewed by
hand. The train/test split is **by idea** (80/20), so no idea appears in both
sets. Ideas from `eval/labelled/` are explicitly excluded — that set is only for
verdict tuning, never training.

**Settings.** `jobs/finetune/qlora.yaml` records the QLoRA configuration used for
the report: 4-bit base model (Qwen2.5-1.5B-Instruct), rank 16, alpha 32, learning
rate 2e-4, 3 epochs, batch size 4. Training runs on Kaggle or Colab; the merged,
quantised GGUF is shipped as a release asset or registry image — weights are
never committed.

**Fallback.** M10 validates model output against `ScoreOut` (score 0–5,
confidence 0–1), retries once on invalid JSON, then falls back to the hosted
model through M5 `/anthropic`. The `model` field contains `fallback` when the
fine-tuned model was not usable, so M13 can count fallbacks on the dashboard.

**Comparison.** The report compares base vs fine-tuned vs hosted on the
hand-checked test set: mean absolute error, share within 1 point, valid-JSON
rate, share of real evidence ids, latency and cost, plus at least one case where
fine-tuning did not help.

**Current state:** the data pipeline, anti-leakage rules and recorded settings
are in place; no model has been trained yet and the comparison table is pending
the Kaggle/Colab run.
