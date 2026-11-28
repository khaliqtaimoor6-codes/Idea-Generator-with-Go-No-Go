"""Prompt and rubric registry. Every file has a version; a content change without a version
bump fails the check (run in CI): `python -m src.registry --check`."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import yaml

LOCK = "registry.lock.json"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:12]


def scan(rubrics_dir: Path, prompts_dir: Path) -> dict[str, dict[str, Any]]:
    """{relative file: {id, version, sha}} for every rubric (*.yaml) and prompt (*.md, *.txt)."""
    out: dict[str, dict[str, Any]] = {}
    for p in sorted(rubrics_dir.glob("*.y*ml")) if rubrics_dir.exists() else []:
        doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        dim, ver = doc.get("dimension"), doc.get("version")
        if not dim or ver is None:
            raise ValueError(f"{p.name}: rubric needs 'dimension' and 'version'")
        out[f"rubrics/{p.name}"] = {"id": f"{dim}@v{ver}", "version": ver, "sha": _sha(p)}
    for p in sorted(x for x in prompts_dir.glob("*") if x.suffix in (".md", ".txt")) \
            if prompts_dir.exists() else []:
        first = p.read_text(encoding="utf-8").splitlines()[:1]
        ver = first[0].split("version:", 1)[1].strip() if first and "version:" in first[0] else None
        if ver is None:
            raise ValueError(f"{p.name}: first line of a prompt must contain 'version: N'")
        out[f"prompts/{p.name}"] = {"id": f"{p.stem}@v{ver}", "version": ver, "sha": _sha(p)}
    return out


def check(current: dict[str, dict[str, Any]], lock: dict[str, dict[str, Any]]) -> list[str]:
    """Problems: content changed but version did not."""
    return [f"{f}: content changed but version is still {c['version']}; bump the version"
            for f, c in current.items()
            if f in lock and lock[f]["sha"] != c["sha"] and lock[f]["version"] == c["version"]]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--check", action="store_true", help="fail if a file changed without a version bump")
    ap.add_argument("--update", action="store_true", help="write the lock file")
    a = ap.parse_args(argv)
    root = Path(a.root)
    cur = scan(root / "rubrics", root / "prompts")
    lock_path = root / LOCK
    lock = json.loads(lock_path.read_text()) if lock_path.exists() else {}
    if a.check:
        problems = check(cur, lock)
        for p in problems:
            print(p, file=sys.stderr)
        return 1 if problems else 0
    if a.update:
        lock_path.write_text(json.dumps(cur, indent=2, sort_keys=True) + "\n")
    print(json.dumps(cur, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
