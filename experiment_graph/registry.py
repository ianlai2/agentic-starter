"""The experiment registry: one row per run that finished with a passing gate, and what
each run has spent of its approved budget.

It lives in ``runs.db`` beside agentgraph's ``run_records``, so ``reflect`` can join them.
The spend is here, not in the gate's memory, so a restarted orchestrator still sees it.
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
CREATE TABLE IF NOT EXISTS spend(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL, kind TEXT NOT NULL, amount REAL NOT NULL, ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS spend_run ON spend(run_id, kind);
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

    def spent(self, run_id: str, kind: str) -> float:
        """What `run_id` has spent of `kind` (calls, gpu_hours) so far."""
        with self._connect() as db:
            q = "SELECT COALESCE(SUM(amount), 0) s FROM spend WHERE run_id=? AND kind=?"
            return float(db.execute(q, (run_id, kind)).fetchone()["s"])

    def spend(self, run_id: str, kind: str, amount: float) -> None:
        """Record spend that already happened (the job's wall-clock hours)."""
        if not (amount >= 0 and amount != float("inf")):
            raise ValueError(f"spend must be a finite amount >= 0, got {amount!r}")
        with self._lock, self._connect() as db:
            db.execute(
                "INSERT INTO spend(run_id, kind, amount, ts) VALUES(?, ?, ?, ?)",
                (run_id, kind, amount, time.time()),
            )

    def reserve(
        self, run_id: str, kind: str, amount: float, limit: float
    ) -> tuple[int, float] | None:
        """Charge up to `amount` of `kind` before the work starts, within `limit`: the
        charge row's id and what was granted (what `limit` leaves, if less), or None when
        nothing is left. Atomic across processes, so two jobs of one run can't both see
        the same allowance; a killed orchestrator leaves the charge in place (`settle`
        lowers it to what was used)."""
        if not (amount >= 0 and amount != float("inf")):
            raise ValueError(f"a reservation must be a finite amount >= 0, got {amount!r}")
        with self._lock:
            db = self._connect()
            try:
                db.execute("BEGIN IMMEDIATE")
                q = "SELECT COALESCE(SUM(amount), 0) s FROM spend WHERE run_id=? AND kind=?"
                granted = min(amount, limit - float(db.execute(q, (run_id, kind)).fetchone()["s"]))
                if granted <= 0:
                    db.execute("ROLLBACK")
                    return None
                cur = db.execute(
                    "INSERT INTO spend(run_id, kind, amount, ts) VALUES(?, ?, ?, ?)",
                    (run_id, kind, granted, time.time()),
                )
                db.execute("COMMIT")
                return int(cur.lastrowid or 0), granted
            finally:
                db.close()

    def settle(self, row_id: int, used: float) -> None:
        """Lower a reservation to what was used; never above what was reserved."""
        if not (used >= 0 and used != float("inf")):
            used = float("inf")  # unknown use keeps the whole reservation
        with self._lock, self._connect() as db:
            db.execute("UPDATE spend SET amount = MIN(amount, ?) WHERE id = ?", (used, row_id))

    def take(self, run_id: str, kind: str, limit: float) -> bool:
        """Spend one `kind` if that keeps the run within `limit`; False, spending nothing,
        if it wouldn't. Atomic across processes: the check and the insert share one
        write transaction."""
        with self._lock:
            db = self._connect()
            try:
                db.execute("BEGIN IMMEDIATE")
                q = "SELECT COALESCE(SUM(amount), 0) s FROM spend WHERE run_id=? AND kind=?"
                if float(db.execute(q, (run_id, kind)).fetchone()["s"]) + 1 > limit:
                    db.execute("ROLLBACK")
                    return False
                db.execute(
                    "INSERT INTO spend(run_id, kind, amount, ts) VALUES(?, ?, 1, ?)",
                    (run_id, kind, time.time()),
                )
                db.execute("COMMIT")
                return True
            finally:
                db.close()
