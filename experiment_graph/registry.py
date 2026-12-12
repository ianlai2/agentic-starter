"""The experiment registry, the budget spend and the signed ledger, all in ``runs.db``.

``experiments`` has one row per run that finished with a passing gate, with the result's
``label`` (``exploratory`` or ``confirmatory``, steering's item 5a); a row written before
the column existed reads as exploratory. It lives beside agentgraph's ``run_records``, so
``reflect`` can join them.

``spend`` is what each run has spent of its approved budget (calls, gpu_hours). It is
here, not in the gate's memory, so a restarted orchestrator still sees it.

``seeds`` is every seed a run's job was about to run, recorded before it ran them: the
gates count them as used, besides the project's ``used_seeds``, so a later run on them
in this registry is exploratory. With a key, the job also signs a ``seeds`` ledger row
naming them, and ``used_seeds`` reads both, so deleting rows of this table makes no seed
fresh (codex, PR 5 row 2). What stays open until the gate is isolated: code running as
the same user can read the key and sign rows itself, and cutting the ledger's tail can
drop the last ``seeds`` row (the table's row is then still there, unless deleted too).

``unsigned`` names each run with a stage row that couldn't be signed, written before
``sign`` returns, so a restarted orchestrator still refuses that run's end marker; when
the database can't take that row either (locked), the run id goes to ``<runs.db>.unsigned``
beside it, which ``sign`` reads too. Unsigned, like ``spend``.

``written`` counts, per run, the stage rows this registry signed, in the same transaction
as each row: the end marker is refused when the ledger holds fewer of the run's stage
rows than were written, so a tail cut before the end is signed (a deleted failing job)
leaves the run unended, in a restarted process too (codex, PR 4 row 3). Unsigned, like
``spend``: code that can rewrite ``runs.db`` can rewrite this count too, which closes
only with an isolated gate.

``ledger`` is what routing and ablation learn from, and nothing else: the gates sign
each stage outcome of a run (``approved``, ``handoff``, ``job``, ``gate``) with an
HMAC-SHA256 key read from a file outside every git work tree, and each row's MAC covers
the MAC of the row before it. ``read_ledger`` re-checks the whole chain and refuses the
ledger if any row was written, edited, reordered or removed in the middle by anything
that doesn't hold the key. The key is read by the gates' own process; it is never put
in a job's or an agent's environment.

Known limits: removing rows from the *end* of the chain leaves a valid chain (the
affected runs then lack their last stage and, by the rules in ``routing.outcome``,
count less or not at all); and an agent running as the same OS user with unrestricted
file reads could read the key. Keep the key where the implementer's sandbox can't read.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import math
import sqlite3
import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

KEY_BYTES = 32

FINDING = "finding:"  # a finding's ledger rows are signed under this prefix and the run's id

LABELS = ("exploratory", "confirmatory")  # a pass row's result, as the gate labels it

SCHEMA = """
CREATE TABLE IF NOT EXISTS experiments(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL, change TEXT NOT NULL, ts REAL NOT NULL,
  code_sha TEXT NOT NULL, evidence_sha TEXT NOT NULL, evidence_path TEXT NOT NULL,
  metric TEXT NOT NULL, mean_improvement REAL NOT NULL, min_improvement REAL NOT NULL,
  verdict TEXT NOT NULL, label TEXT NOT NULL DEFAULT 'exploratory');
CREATE TABLE IF NOT EXISTS spend(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL, kind TEXT NOT NULL, amount REAL NOT NULL, ts REAL NOT NULL);
CREATE INDEX IF NOT EXISTS spend_run ON spend(run_id, kind);
CREATE TABLE IF NOT EXISTS seeds(
  run_id TEXT NOT NULL, seed INTEGER NOT NULL, ts REAL NOT NULL, PRIMARY KEY(run_id, seed));
CREATE TABLE IF NOT EXISTS unsigned(
  run_id TEXT NOT NULL, event TEXT NOT NULL, ts REAL NOT NULL);
CREATE TABLE IF NOT EXISTS written(run_id TEXT PRIMARY KEY, rows INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS findings(
  source TEXT PRIMARY KEY, run_id TEXT NOT NULL, agent TEXT NOT NULL,
  classes TEXT NOT NULL, line TEXT NOT NULL, ts REAL NOT NULL);
CREATE TABLE IF NOT EXISTS ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL, event TEXT NOT NULL, detail TEXT NOT NULL, ts REAL NOT NULL,
  mac TEXT NOT NULL);
"""


class LedgerError(Exception):
    """The ledger or its key can't be trusted; the message names the fix."""


class UnrecordedSign(RuntimeError):
    """A sign failed and neither the registry nor the file beside it could record that:
    the run can't be closed safely, so it is signed no further in this process."""


@dataclass(frozen=True)
class Signed:
    """One verified ledger row."""

    run_id: str
    event: str
    detail: dict[str, Any]
    ts: float


def work_tree_of(path: Path) -> Path | None:
    """The git work tree `path` is inside (a `.git` directory or file above it), if any."""
    for parent in path.resolve().parents:
        if (parent / ".git").exists():
            return parent
    return None


def _key(key_file: Path) -> bytes:
    if (tree := work_tree_of(key_file)) is not None:
        raise LedgerError(
            f"{key_file}: the ledger key is inside the git work tree {tree}, where an"
            " implementer's worktree could read it and sign its own reward. Keep it outside"
            " any git work tree, e.g. ~/.local/state/<project>/ledger.key"
        )
    if not key_file.is_file():
        raise LedgerError(f"{key_file}: ledger key not found; create one with 32+ random bytes")
    key = key_file.read_bytes()
    if len(key) < KEY_BYTES:
        raise LedgerError(
            f"{key_file}: the ledger key has {len(key)} bytes; it needs at least {KEY_BYTES}"
            " random bytes (e.g. head -c 32 /dev/urandom > ledger.key)"
        )
    return key


def read_key(key_file: Path) -> bytes:
    """The ledger key's bytes, refused inside a git work tree, missing or too short."""
    return _key(key_file)


def _mac(key: bytes, prev: str, run_id: str, event: str, detail: str, ts: float) -> str:
    msg = json.dumps([prev, run_id, event, detail, ts], separators=(",", ":"))
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).hexdigest()


def _not_finite(name: str) -> Any:
    raise ValueError(f"{name} is not a finite number")


def _finite_float(text: str) -> float:
    """A JSON number as a float, refused when it isn't finite: `1e999` parses to infinity
    without being one of the constants `_not_finite` sees (codex, PR 4 row 6)."""
    value = float(text)
    if not math.isfinite(value):
        raise ValueError(f"{text} is not a finite number")
    return value


def read_ledger(runs_db: Path, key_file: Path) -> list[Signed]:
    """Every ledger row, in order, after checking the whole chain against the key.

    No database or no ledger table yet is an empty ledger; one row that fails the
    check refuses the whole ledger (fail closed), naming the row.
    """
    return _read_signed(runs_db, _key(key_file))


def _read_signed(runs_db: Path, key: bytes) -> list[Signed]:
    """`read_ledger` with the key's bytes already read."""
    if not runs_db.is_file():
        return []
    try:
        db = sqlite3.connect(f"file:{runs_db.as_posix()}?mode=ro", uri=True)
        try:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "ledger" not in tables:
                return []
            rows = db.execute(
                "SELECT id, run_id, event, detail, ts, mac FROM ledger ORDER BY id"
            ).fetchall()
        finally:
            db.close()
    except sqlite3.DatabaseError as err:
        raise LedgerError(f"{runs_db} can't be read as a database: {err}") from err
    out, prev = [], ""
    for row_id, run_id, event, detail, ts, mac in rows:
        want = _mac(key, prev, str(run_id), str(event), str(detail), float(ts))
        if not hmac.compare_digest(want, str(mac)):
            raise LedgerError(
                f"{runs_db}: ledger row {row_id} fails its integrity check: something other"
                " than the gates wrote, changed or removed ledger rows. Don't route or"
                " ablate from this file; find what wrote to it."
            )
        try:
            parsed = json.loads(str(detail), parse_constant=_not_finite, parse_float=_finite_float)
        except (ValueError, json.JSONDecodeError) as err:
            raise LedgerError(
                f"{runs_db}: ledger row {row_id} is signed but its detail is not finite JSON"
                f" ({err}): don't route or ablate from this file"
            ) from err
        if not isinstance(parsed, dict):
            raise LedgerError(
                f"{runs_db}: ledger row {row_id} is signed but its detail is not an object:"
                " don't route or ablate from this file"
            )
        out.append(Signed(str(run_id), str(event), parsed, float(ts)))
        prev = str(mac)
    return out


def _table_findings(runs_db: Path) -> tuple[list[tuple[int, dict[str, Any]]], list[str]]:
    """The findings table's rows, read-only and in the order recorded, each with its
    position (rowid), and a line for each row that can't be read, named by its position."""
    if not runs_db.is_file():
        return [], []
    try:
        db = sqlite3.connect(f"file:{runs_db.as_posix()}?mode=ro", uri=True)
        try:
            q = "SELECT 1 FROM sqlite_master WHERE type='table' AND name='findings'"
            if db.execute(q).fetchone() is None:
                return [], []
            rows = db.execute(
                "SELECT rowid, source, run_id, agent, classes, line, ts FROM findings"
                " ORDER BY rowid"
            ).fetchall()
        finally:
            db.close()
    except sqlite3.DatabaseError as err:
        raise LedgerError(f"{runs_db} can't be read as a database: {err}") from err
    good: list[tuple[int, dict[str, Any]]] = []
    bad: list[str] = []
    for rowid, source, run_id, agent, classes, line, ts in rows:
        try:
            named = json.loads(classes)
            if not isinstance(named, list) or None in (source, run_id, agent, line):
                raise ValueError("not a finding's shape")
            good.append(
                (
                    int(rowid),
                    {
                        "source": str(source),
                        "run_id": str(run_id),
                        "agent": str(agent),
                        "classes": named,
                        "line": str(line),
                        "ts": _finite_float(str(ts)),
                    },
                )
            )
        except (TypeError, ValueError):
            bad.append(f"findings table row {rowid} can't be read: corrupt, not shown")
    return good, bad


def checked_findings(runs_db: Path, key: bytes | None) -> tuple[list[dict[str, Any]], list[str]]:
    """Every recorded finding, oldest first, and what was wrong with the table, read-only.

    With a key the signed rows are the findings, read first and in the order signed,
    whichever store still holds them: deleting the table's rows hides nothing and moves
    nothing. A table row that differs from its signed row, or that has none, is tampered,
    and a row that can't be read is corrupt: each is named in the second list by its
    position in the table (and, for one that differs, by what its signed row says), never
    by text only the table holds (codex, row 5 of the review of 995264c..77fb5b5), and its
    text is never returned. One bad row costs only itself (row 7). A ledger that fails its
    check raises LedgerError. With no key, the table's readable rows, in the order recorded
    (insertion order, not the clock, which can tie)."""
    signed: dict[str, dict[str, Any]] = {}
    if key is not None:
        for e in _read_signed(runs_db, key):
            if e.event != "finding" or not e.run_id.startswith(FINDING):
                continue
            source = str(e.detail.get("source"))
            signed.setdefault(
                source,
                {
                    "source": source,
                    "run_id": e.run_id.removeprefix(FINDING),
                    "agent": str(e.detail.get("agent")),
                    "classes": e.detail.get("classes") or [],
                    "line": str(e.detail.get("line")),
                    "ts": e.ts,
                },
            )
    table, problems = _table_findings(runs_db)
    if key is None:
        return [row for _, row in table], problems
    for rowid, row in table:
        mine = signed.get(row["source"])
        if mine is None:
            problems.append(f"findings table row {rowid} has no signed row: tampered, not shown")
        elif any(row[k] != mine[k] for k in ("run_id", "agent", "classes", "line")):
            problems.append(
                f"findings table row {rowid} (finding {mine['source']} of run"
                f" {mine['run_id']}, as signed) differs from its signed row: tampered; the"
                " signed row is shown"
            )
    return list(signed.values()), problems


class Registry:
    def __init__(self, path: str | Path, key_file: Path | None = None):
        self.path = Path(path)
        self._key = _key(Path(key_file)) if key_file is not None else None
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._unsigned: set[str] = set()  # runs with a stage row that couldn't be signed
        self._unrecorded: set[str] = set()  # ...and where not even that could be recorded
        with self._connect() as db:
            db.executescript(SCHEMA)
            have = {r["name"] for r in db.execute("PRAGMA table_info(experiments)")}
            if "label" not in have:  # a registry from before labels: its rows are exploratory
                db.execute(
                    "ALTER TABLE experiments ADD COLUMN label TEXT NOT NULL DEFAULT 'exploratory'"
                )

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        return db

    def record(self, **row: Any) -> None:
        cols = ("run_id", "change", "code_sha", "evidence_sha", "evidence_path", "metric",
                "mean_improvement", "min_improvement", "verdict", "label")  # fmt: skip
        missing = [c for c in cols if row.get(c) in (None, "")]
        if missing:
            raise ValueError(f"registry row is missing {missing}")
        if row["label"] not in LABELS:
            raise ValueError(f"registry row label {row['label']!r} is not one of {LABELS}")
        with self._lock, self._connect() as db:
            marks = ", ".join("?" * len(cols))
            db.execute(
                f"INSERT INTO experiments({', '.join(cols)}, ts) VALUES({marks}, ?)",
                (*(row[c] for c in cols), time.time()),
            )

    def sign(self, run_id: str, event: str, **detail: Any) -> bool:
        """Append one signed ledger row; True once it is written.

        Without a key it signs nothing. A row that can't be written is a stage with no
        signed outcome, and returns False. Once one of a run's rows couldn't be signed, its
        ``end`` marker is refused too, also by a restarted process (the failed stage is
        persisted first), so the run never ends and counts neither way: an earlier pass
        can't stand for a later stage that went unsigned. When neither the registry nor the
        file beside it can record that failure, it raises ``UnrecordedSign`` into the gate,
        and every later sign of that run in this process raises it too: a restarted process
        could not know the run must stay open, so it is stopped here (codex's second round
        on PR 5, row 4).
        """
        if self._key is None or not run_id:
            return False
        if run_id in self._unrecorded:
            raise UnrecordedSign(
                f"run {run_id}: an earlier sign failed and couldn't be recorded, so nothing"
                " more is signed for it in this process"
            )
        if event == "end" and self._went_unsigned(run_id):
            return False
        if not self._write(run_id, event, detail):
            self._unsigned.add(run_id)
            if not self._persist_unsigned(run_id, event):
                self._unrecorded.add(run_id)
                raise UnrecordedSign(
                    f"run {run_id}: the {event!r} row couldn't be signed, and neither the"
                    f" registry nor {self._unsigned_file.name} could record that: free the"
                    " registry (a lock, a full disk, permissions) and start the run again"
                )
            return False
        return True

    @property
    def _unsigned_file(self) -> Path:
        return self.path.with_name(self.path.name + ".unsigned")

    def _persist_unsigned(self, run_id: str, event: str) -> bool:
        """Keep, past a restart, that a stage of `run_id` went unsigned: a row in the
        registry, or, when the database refuses that too, a line in the file beside it.
        False when neither could be written."""
        try:
            with self._lock, self._connect() as db:
                db.execute(
                    "INSERT INTO unsigned(run_id, event, ts) VALUES(?, ?, ?)",
                    (run_id, event, time.time()),
                )
            return True
        except sqlite3.Error:
            pass
        try:
            with self._unsigned_file.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"run_id": run_id, "event": event}) + "\n")
        except OSError:
            return False
        return True

    def _went_unsigned(self, run_id: str) -> bool:
        """Whether a stage of `run_id` went unsigned, in this process or an earlier one;
        True when that can't be read, so an end marker is never written on a guess."""
        if run_id in self._unsigned:
            return True
        try:
            with self._connect() as db:
                q = "SELECT 1 FROM unsigned WHERE run_id = ? LIMIT 1"
                if db.execute(q, (run_id,)).fetchone() is not None:
                    return True
        except sqlite3.Error:
            return True
        try:
            lines = self._unsigned_file.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return False
        except (OSError, UnicodeDecodeError):
            return True
        for line in lines:
            try:
                if json.loads(line).get("run_id") == run_id:
                    return True
            except (ValueError, AttributeError):
                return True  # a line that can't be read could name this run
        return False

    def _write(self, run_id: str, event: str, detail: dict[str, Any]) -> bool:
        assert self._key is not None
        try:
            body = json.dumps(detail, sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError):
            return False  # NaN, infinity or an unserialisable value: nothing is signed
        try:
            with self._lock:
                db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
                try:
                    db.execute("BEGIN IMMEDIATE")  # the chain needs one writer at a time
                    last = db.execute("SELECT mac FROM ledger ORDER BY id DESC LIMIT 1").fetchone()
                    if event == "end":  # the run's end marker counts its stage rows so far
                        (n,) = db.execute(
                            "SELECT COUNT(*) FROM ledger WHERE run_id = ? AND event != 'plan'",
                            (run_id,),
                        ).fetchone()
                        if int(n) < self._written(db, run_id):  # a cut tail: never ended
                            db.execute("ROLLBACK")
                            return False
                        body = json.dumps({"rows": int(n)}, separators=(",", ":"))
                    ts = time.time()
                    mac = _mac(self._key, last[0] if last else "", run_id, event, body, ts)
                    db.execute(
                        "INSERT INTO ledger(run_id, event, detail, ts, mac) VALUES(?, ?, ?, ?, ?)",
                        (run_id, event, body, ts, mac),
                    )
                    if event not in ("end", "plan"):
                        db.execute(
                            "INSERT INTO written(run_id, rows) VALUES(?, 1) ON CONFLICT(run_id)"
                            " DO UPDATE SET rows = rows + 1",
                            (run_id,),
                        )
                    db.execute("COMMIT")
                finally:
                    db.close()
        except sqlite3.Error:
            return False
        return True

    @staticmethod
    def _written(db: sqlite3.Connection, run_id: str) -> int:
        """The stage rows of `run_id` this registry signed (`written`); 0 for a run signed
        before the count was kept."""
        row = db.execute("SELECT rows FROM written WHERE run_id = ?", (run_id,)).fetchone()
        return int(row[0]) if row else 0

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

    def use_seeds(self, run_id: str, seeds: Iterable[int]) -> None:
        """Record `seeds` as used by `run_id`, before its job runs them: a later run on
        them is exploratory. A seed already recorded for the run is kept as it was (a
        rework runs the same seeds); a failed write raises, and the job then runs nothing."""
        rows = [(run_id, int(s), time.time()) for s in seeds]
        with self._lock, self._connect() as db:
            db.executemany("INSERT OR IGNORE INTO seeds(run_id, seed, ts) VALUES(?, ?, ?)", rows)
        # With a key, the same seeds as a signed ledger row: deleting the table's rows
        # then makes no seed fresh (codex, PR 5 row 2). Unsigned, the job runs nothing.
        if self._key is not None and not self._write(
            run_id, "seeds", {"seeds": sorted({r[1] for r in rows})}
        ):
            raise LedgerError(f"the seeds of run {run_id} couldn't be signed into the ledger")

    def used_seeds(self, besides: str = "") -> dict[int, list[str]]:
        """Each seed a run recorded as used (`use_seeds`), with the runs that used it, but
        for the run `besides` (the asking run's own seeds don't make it stale). With a key,
        the signed ``seeds`` rows count too, so a seed deleted from the table stays used; a
        ledger that fails its check raises LedgerError, and the callers fail closed."""
        found: dict[int, list[str]] = {}
        with self._connect() as db:
            q = "SELECT seed, run_id FROM seeds WHERE run_id != ? ORDER BY seed, ts, run_id"
            for row in db.execute(q, (besides,)):
                found.setdefault(int(row["seed"]), []).append(str(row["run_id"]))
        if self._key is not None:
            for e in _read_signed(self.path, self._key):
                if e.event != "seeds" or e.run_id == besides:
                    continue
                listed = e.detail.get("seeds")
                if not isinstance(listed, list) or not all(type(x) is int for x in listed):
                    raise LedgerError(f"a signed seeds row of run {e.run_id} lists no seeds")
                for seed in listed:
                    runs = found.setdefault(seed, [])
                    if e.run_id not in runs:
                        runs.append(e.run_id)
        return dict(sorted(found.items()))

    def add_finding(
        self, source: str, run_id: str, agent: str, classes: list[str], line: str
    ) -> bool:
        """Record one finding (reflect-findings) unless its `source` is recorded already;
        True when it is new. With a key, a new finding is first a signed ledger row, under
        the id ``finding:<run>``, which no run has: it is no stage of the run, so it moves
        neither the run's end marker nor its credit, and a sign that fails marks no run
        unsigned. That failure raises LedgerError for the caller to report, before the
        table holds the finding, so the next pass signs it again: a finding is never in
        the table unsigned when there is a key. (Two passes at once may sign one twice;
        `findings` reads one per source.)"""
        with self._lock, self._connect() as db:
            q = "SELECT 1 FROM findings WHERE source = ?"
            if db.execute(q, (source,)).fetchone() is not None:
                return False
        if self._key is not None:
            detail = {"source": source, "agent": agent, "classes": list(classes), "line": line}
            if not self._write(FINDING + run_id, "finding", detail):
                raise LedgerError(f"the finding {source} of run {run_id} couldn't be signed")
        row = (source, run_id, agent, json.dumps(list(classes)), line, time.time())
        with self._lock, self._connect() as db:
            cur = db.execute(
                "INSERT OR IGNORE INTO findings(source, run_id, agent, classes, line, ts)"
                " VALUES(?, ?, ?, ?, ?, ?)",
                row,
            )
            return cur.rowcount == 1

    def findings(self) -> list[dict[str, Any]]:
        """The findings `checked_findings` shows."""
        return self.checked_findings()[0]

    @property
    def key(self) -> bytes | None:
        """The ledger key's bytes, or None for a registry opened without one."""
        return self._key

    def checked_findings(self) -> tuple[list[dict[str, Any]], list[str]]:
        """`checked_findings` on this registry, with its key."""
        return checked_findings(self.path, self._key)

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
