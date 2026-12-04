"""Compare two members' independent labels on the shared idea set.

Usage: python compare_labels.py labels-bajwa.jsonl labels-taimoor.jsonl

Each input line is {"id": "l01", "human_verdict": "GO"}.  Prints agreement
and every disagreement so we can resolve them and write the agreed label into
ideas.jsonl.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path


def load(path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        out[row["id"]] = row["human_verdict"]
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: python compare_labels.py <labels-a.jsonl> <labels-b.jsonl>", file=sys.stderr)
        return 2
    a, b = load(argv[1]), load(argv[2])
    if set(a) != set(b):
        print(f"WARNING: different idea ids: only-a={sorted(set(a)-set(b))} only-b={sorted(set(b)-set(a))}")

    common = sorted(set(a) & set(b))
    agree = [i for i in common if a[i] == b[i]]
    disagree = [i for i in common if a[i] != b[i]]

    ideas = {}
    idea_path = Path(__file__).with_name("ideas.jsonl")
    if idea_path.exists():
        for line in idea_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                ideas[row["id"]] = row["idea_text"]

    print(f"agreement: {len(agree)}/{len(common)} ({100*len(agree)/max(1,len(common)):.0f}%)")
    if disagree:
        print("\ndisagreements:")
        for i in disagree:
            print(f"  {i}: {Path(argv[1]).stem}={a[i]}, {Path(argv[2]).stem}={b[i]}")
            if i in ideas:
                print(f"      {ideas[i][:100]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
