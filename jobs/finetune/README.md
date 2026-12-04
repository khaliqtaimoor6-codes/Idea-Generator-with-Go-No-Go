# M10t: fine-tuning the M10 scorer

A 1.5B model fine-tuned with QLoRA to score one idea on one dimension. It reads the rubric, the student
profile and real evidence quotes, then returns JSON with `score`, `confidence`, `evidence_ids` and `reason`.
It abstains (score 0, confidence 0, no ids) when the evidence is not enough to judge.

## Pipeline

| Step | File | Output |
|---|---|---|
| 60 training ideas, 4 student profiles (none overlap `eval/labelled/`: max TF-IDF similarity 0.28) | `ideas.jsonl` | |
| Evidence: top 5 chunks per idea (TF-IDF) from the real KB snapshot (2,473 cards: GitHub, HN, StackExchange) | `make_sheet.py` | labelling page |
| Draft labels for all 360 (idea, dimension) pairs, written by Claude | `drafts.py` | |
| Hand check of all 60 ideas in the labelling page; 88 of 360 pairs are abstentions | `sheet_template.html` | `labels/m10-labels.jsonl` |
| Chat-format dataset, split **by idea** 80/20 (seed 13) | `build_dataset.py` | `data/train.jsonl` (288), `data/test.jsonl` (72) |
| QLoRA training + evaluation + GGUF export on a free Colab T4 | `train_colab.ipynb` | `results/results.json`, `scorer-q8_0.gguf` |

The prompt lives in `services/model-server/src/prompt.py` and is imported by `build_dataset.py`, so M10
serves the model with exactly the text it was trained on.

Settings (`qlora.yaml`): Qwen2.5-1.5B-Instruct, 4-bit nf4, LoRA r16 / alpha 32 on all projection layers,
lr 2e-4 cosine, 3 epochs, batch 4, max 1,536 tokens, loss on the answer only.

## Results (test set: 12 unseen ideas, 72 pairs)

| | Base Qwen2.5-1.5B | Fine-tuned (QLoRA) | Hosted model |
|---|---|---|---|
| Valid JSON | 93.1% | **100%** | not measured (no API key) |
| Abstain agreement | 75.0% | **84.7%** | |
| Mean absolute error (scored pairs) | 1.87 | **0.98** | |
| Within 1 point | 41.3% | **69.6%** | |
| Cites real evidence ids | 21.9% | **87.2%** | |
| Mean latency (T4, greedy) | 9.8 s | 7.0 s | |
| Cost | $0 | $0 | |

**Where fine-tuning did not help:** idea t07 (internship search engine), competition. The label is 3: two
cards show similar agents, but ranking by skill match is a distinct angle. The fine-tuned model abstained
("not enough evidence to judge"), while the base model gave 1, which is closer. The fine-tuned model
learned to abstain on thin evidence (88 of 360 training labels are abstentions) and sometimes abstains
when two cards are enough to judge.

**Limits:** the labels were drafted by Claude and checked by one person, so these numbers measure agreement
with those labels. The test set is small (72 pairs). Numbers are from the second Colab run (see below).

**Merge bug found by testing the GGUF:** the first export used PEFT's `merge_and_unload()` and the GGUF it
produced answered exactly like the base model (code fences, ids without `#c0`, invalid JSON). The notebook
now merges by hand (`W += B @ A * alpha/r`), asserts all 196 LoRA pairs were applied, and checks the merged
model answers in the trained format before converting.

**Checked locally through M10 (laptop CPU, llama.cpp b12992):** t03 competition 2 (label 2), t34
demand_pain abstained (label: abstain), t03 feasibility 2 (label 5, a miss); 11 to 22 s per answer on CPU.
The full M9 -> M10 -> llama.cpp chain returned cited competition and differentiation scores and a
duplicate product for t07.

## Serving

The weights stay out of git (1.6 GB GGUF, attached as a release asset). Run it with llama.cpp and point
M10 at it:

```bash
llama-server -m scorer-q8_0.gguf --port 8080 -c 4096
LLAMA_URL=http://localhost:8080 STUB_MODE=false uvicorn src.main:app   # in services/model-server
```

`prepare.py` is the earlier data-prep scaffold. The trained model uses `build_dataset.py`.
