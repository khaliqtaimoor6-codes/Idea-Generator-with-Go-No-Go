"""Trace store: one JSON-lines file per run on a volume (Guide: traces/*.jsonl)."""
from __future__ import annotations

import re
import threading
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

from contracts import TraceRecord

_SAFE_ID = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


class TraceStore:
    def __init__(self, directory: str | Path) -> None:
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._runs: dict[str, list[TraceRecord]] = defaultdict(list)
        for f in sorted(self.dir.glob("*.jsonl")):
            for line in f.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = TraceRecord.model_validate_json(line)
                    self._runs[rec.run_id].append(rec)

    def _path(self, run_id: str) -> Path:
        if not _SAFE_ID.match(run_id):  # run ids become file names: no path tricks
            raise ValueError("invalid run id")
        return self.dir / f"{run_id}.jsonl"

    def append(self, rec: TraceRecord) -> None:
        path = self._path(rec.run_id)
        with self._lock, path.open("a", encoding="utf-8") as f:
            f.write(rec.model_dump_json() + "\n")
            self._runs[rec.run_id].append(rec)

    def get(self, run_id: str) -> list[TraceRecord]:
        self._path(run_id)
        return sorted(self._runs.get(run_id, []), key=lambda r: r.step_id)

    def run_ids(self) -> list[str]:
        return list(self._runs)

    def all(self) -> Iterator[TraceRecord]:
        for recs in list(self._runs.values()):
            yield from recs
