"""The experiment registry: one row per run that finished with a passing gate.

It lives in ``runs.db`` beside agentgraph's ``run_records``, so ``reflect`` can join them.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS experiments(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL, change TEXT NOT NULL, ts REAL NOT NULL,
  code_sha TEXT NOT NULL, evidence_sha TEXT NOT NULL, evidence_path TEXT NOT NULL,
  metric TEXT NOT NULL, mean_improvement REAL NOT NULL, min_improvement REAL NOT NULL,
  verdict TEXT NOT NULL);
"""


class Registry:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        with self._connect() as db:
            db.executescript(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    def record(self, **row: Any) -> None:
        cols = ("run_id", "change", "code_sha", "evidence_sha", "evidence_path", "metric",
                "mean_improvement", "min_improvement", "verdict")  # fmt: skip
        missing = [c for c in cols if row.get(c) in (None, "")]
        if missing:
            raise ValueError(f"registry row is missing {missing}")
        with self._lock, self._connect() as db:
            marks = ", ".join("?" * len(cols))
            db.execute(
                f"INSERT INTO experiments({', '.join(cols)}, ts) VALUES({marks}, ?)",
                (*(row[c] for c in cols), time.time()),
            )

    def rows(self) -> list[dict[str, Any]]:
        with self._connect() as db:
            return [dict(r) for r in db.execute("SELECT * FROM experiments ORDER BY id")]
