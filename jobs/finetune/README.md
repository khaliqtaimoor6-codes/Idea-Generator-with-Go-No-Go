# M10t Fine-tuning pipeline

Prepares training data for the M10 scorer model and records the QLoRA settings.

## Rules (BAJWA_ONBOARDING.md step 10)

- 300+ `(idea, evidence, dimension)` examples covering all six dimensions and
  all score levels
- draft labels with the hosted model, then **hand-check 60+**
- split **by idea** (80/20) so no idea appears in both train and test
- **never** use ideas from `eval/labelled/` for training

## Usage

```bash
python jobs/finetune/prepare.py --kb-snapshot k8s/snapshot.jsonl \
    --out jobs/finetune/data --min-examples 300 --hand-check 60
```

Outputs `train.jsonl` and `test.jsonl` with one example per
`(idea, dimension)`, each citing `evidence_ids` of the form
`<card_id>#c<n>`. `score` is left `null` until the hosted model drafts it;
`hand_checked` tracks the 60+ reviewed labels.

## QLoRA settings

Recorded in `qlora.yaml`: 1–3B base model, 4-bit quantization, rank 16,
learning rate 2e-4, 3 epochs, batch size 4. Run on Kaggle or Colab; merge and
quantise to GGUF, then load into M10 via a release asset or registry — weights
are never committed.

## Comparison

After training, compare base vs fine-tuned vs hosted model on the hand-checked
test set: mean absolute error, share within 1 point, valid-JSON rate, share of
real evidence ids, latency and cost, plus one case where fine-tuning did not
help.
