import asyncio
import logging
import gzip
import json
import re
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from .paths import project_key
from .security import redact

RunStatus = Literal["queued", "running", "waiting", "paused", "failed", "stopped", "done"]
Actor = Literal["you", "workbench", "agent"]
_ACTIVE = ("queued", "running", "waiting", "paused")


@dataclass
class Event:
    run_id: int
    seq: int
    ts: float
    actor: Actor
    kind: str
    step_id: str | None
    data: dict


@dataclass
class RunRow:
    id: int
    project_path: str
    pipeline_file: str
    title: str
    slot_key: str
    status: RunStatus
    started_at: float
    ended_at: float | None
    cost_usd: float
    tokens: int
    budget_usd: float
    branch: str | None
    inputs: dict = field(default_factory=dict)
    from_run: int | None = None  # a re-run: the run it was started from, and the step it started at
    from_step: str | None = None
    to_step: str | None = None  # a teammate's handed run: the last step it does


_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_path TEXT, pipeline_file TEXT, title TEXT,
  slot_key TEXT, status TEXT, started_at REAL, ended_at REAL, cost_usd REAL DEFAULT 0,
  tokens INTEGER DEFAULT 0, budget_usd REAL, branch TEXT);
CREATE TABLE IF NOT EXISTS events(
  run_id INTEGER, seq INTEGER, ts REAL, actor TEXT, kind TEXT, step_id TEXT, data TEXT,
  PRIMARY KEY(run_id, seq));
CREATE TABLE IF NOT EXISTS projects(
  key TEXT PRIMARY KEY, path TEXT, first_opened REAL, last_opened REAL);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
"""
TRANSCRIPT_DAYS = "transcript_days"


def _redact_deep(v: Any) -> Any:
    if isinstance(v, str):
        return redact(v)
    if isinstance(v, dict):
        return {k: _redact_deep(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_redact_deep(x) for x in v]
    return v


def _run(r: sqlite3.Row) -> RunRow:
    d = dict(r)
    d["inputs"] = json.loads(d["inputs"] or "{}")
    return RunRow(**d)


class Store:
    def __init__(self, home: Path):
        self.home = Path(home)
        self.home.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(self.home / "workbench.sqlite", check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(_SCHEMA)
        cols = {c["name"] for c in self._db.execute("PRAGMA table_info(runs)")}
        for col, kind in (("inputs", "TEXT"), ("from_run", "INTEGER"), ("from_step", "TEXT"), ("to_step", "TEXT")):
            if col not in cols:
                with self._db:
                    self._db.execute(f"ALTER TABLE runs ADD COLUMN {col} {kind}")

    def _q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        with self._lock, self._db:
            return self._db.execute(sql, args).fetchall()

    def get_setting(self, key: str, default: Any) -> Any:
        rows = self._q("SELECT value FROM settings WHERE key=?", (key,))
        return json.loads(rows[0]["value"]) if rows else default

    def set_setting(self, key: str, value: Any) -> None:
        self._q("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)))

    def add_project(self, path: Path) -> tuple[str, int]:
        """Remember a project; returns (key, line_index), line_index = order of first open mod 4."""
        path, key, now = Path(path).resolve(), project_key(path), time.time()
        with self._lock, self._db:
            row = self._db.execute("SELECT rowid FROM projects WHERE key=?", (key,)).fetchone()
            if row is None:
                n = self._db.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
                self._db.execute("INSERT INTO projects VALUES(?,?,?,?)", (key, str(path), now, now))
                return key, n % 4
            self._db.execute("UPDATE projects SET last_opened=? WHERE key=?", (now, key))
            n = self._db.execute("SELECT COUNT(*) FROM projects WHERE rowid<?", (row[0],)).fetchone()[0]
            return key, n % 4

    def projects(self) -> list[dict]:
        """Most recently opened first; includes line_index."""
        rows = self._q("SELECT * FROM projects ORDER BY rowid")
        out = [{"key": r["key"], "path": r["path"], "first_opened": r["first_opened"],
                "last_opened": r["last_opened"], "line_index": i % 4}
               for i, r in enumerate(rows)]
        return sorted(out, key=lambda p: -p["last_opened"])

    def create_run(self, project: Path, pipeline_file: str, title: str, slot_key: str,
                   branch: str | None, budget_usd: float, from_run: int | None = None,
                   from_step: str | None = None, to_step: str | None = None) -> int:
        with self._lock, self._db:
            cur = self._db.execute(
                "INSERT INTO runs(project_path,pipeline_file,title,slot_key,status,started_at,budget_usd,branch,"
                "from_run,from_step,to_step) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (str(Path(project).resolve()), pipeline_file, title, slot_key, "queued", time.time(), budget_usd, branch,
                 from_run, from_step, to_step))
            return cur.lastrowid

    def set_inputs(self, run_id: int, values: dict) -> None:
        self._q("UPDATE runs SET inputs=? WHERE id=?", (json.dumps(values), run_id))

    def delete_run(self, run_id: int) -> None:  # only for a run that never started
        self._q("DELETE FROM runs WHERE id=?", (run_id,))

    def get_run(self, run_id: int) -> RunRow:
        rows = self._q("SELECT * FROM runs WHERE id=?", (run_id,))
        if not rows:
            raise KeyError(run_id)
        return _run(rows[0])

    def set_status(self, run_id: int, status: RunStatus) -> None:
        ended = None if status in _ACTIVE else time.time()
        self._q("UPDATE runs SET status=?, ended_at=? WHERE id=?", (status, ended, run_id))

    def set_budget(self, run_id: int, usd: float) -> None:
        self._q("UPDATE runs SET budget_usd=? WHERE id=?", (usd, run_id))

    def add_usage(self, run_id: int, usd: float, tokens: int) -> None:
        self._q("UPDATE runs SET cost_usd=cost_usd+?, tokens=tokens+? WHERE id=?", (usd, tokens, run_id))

    def append_event(self, run_id: int, actor: Actor, kind: str, step_id: str | None, data: dict) -> Event:
        data = _redact_deep(data)
        ts = time.time()
        with self._lock, self._db:
            seq = self._db.execute("SELECT COALESCE(MAX(seq),0)+1 FROM events WHERE run_id=?", (run_id,)).fetchone()[0]
            self._db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?)",
                             (run_id, seq, ts, actor, kind, step_id, json.dumps(data)))
        return Event(run_id, seq, ts, actor, kind, step_id, data)

    def events(self, run_id: int, after_seq: int = 0) -> list[Event]:
        rows = self._q("SELECT * FROM events WHERE run_id=? AND seq>? ORDER BY seq", (run_id, after_seq))
        return [Event(r["run_id"], r["seq"], r["ts"], r["actor"], r["kind"], r["step_id"], json.loads(r["data"]))
                for r in rows]

    def runs(self, project: Path) -> list[RunRow]:
        return [_run(r) for r in self._q("SELECT * FROM runs WHERE project_path=? ORDER BY id DESC",
                                         (str(Path(project).resolve()),))]

    def recent_runs(self, limit: int) -> list[RunRow]:
        return [_run(r) for r in self._q("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,))]

    def active_runs(self) -> list[RunRow]:
        marks = ",".join("?" * len(_ACTIVE))
        return [_run(r) for r in self._q(f"SELECT * FROM runs WHERE status IN ({marks}) ORDER BY id", _ACTIVE)]

    def _tfile(self, run_id: int, step_id: str) -> Path:
        if not re.fullmatch(r"[\w.-]+", step_id) or step_id in (".", ".."):
            raise ValueError(f"invalid step id: {step_id!r}")
        return self.home / "transcripts" / str(run_id) / f"{step_id}.jsonl.gz"

    def append_transcript(self, run_id: int, step_id: str, entry: dict) -> None:
        f = self._tfile(run_id, step_id)
        line = json.dumps(_redact_deep(entry))
        with self._lock:
            f.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(f, "at", encoding="utf-8") as fh:
                fh.write(line + "\n")

    def transcript(self, run_id: int, step_id: str, after: int = 0) -> list[dict]:
        """The step's records, leaving out the first `after` (the file is only appended to)."""
        f = self._tfile(run_id, step_id)
        with self._lock:
            if not f.exists():
                return []
            with gzip.open(f, "rt", encoding="utf-8") as fh:
                return [json.loads(x) for x in [x for x in fh.read().splitlines() if x][after:]]

    def purge_transcripts(self, older_than_days: int) -> int:
        cutoff = time.time() - older_than_days * 86400
        n = 0
        with self._lock:
            for f in (self.home / "transcripts").glob("*/*.jsonl.gz"):
                if f.stat().st_mtime < cutoff:
                    f.unlink()
                    n += 1
        return n

    def storage_bytes(self, project: Path) -> int:
        """Transcript files plus event rows of this project's runs."""
        runs = self.runs(project)
        total = sum(f.stat().st_size for r in runs
                    for f in (self.home / "transcripts" / str(r.id)).glob("*.jsonl.gz"))
        if runs:
            marks = ",".join("?" * len(runs))
            total += self._q(f"SELECT COALESCE(SUM(LENGTH(data)),0) FROM events WHERE run_id IN ({marks})",
                             tuple(r.id for r in runs))[0][0]
        return total


def retention_pass(store: Store) -> int:
    return store.purge_transcripts(store.get_setting(TRANSCRIPT_DAYS, 30))


async def retention_loop(store: Store, every_s: float = 6 * 3600) -> None:
    while True:
        try:
            await asyncio.to_thread(retention_pass, store)
        except Exception:  # one failed pass must not stop retention until the next restart
            logging.getLogger(__name__).exception("transcript retention failed")
        await asyncio.sleep(every_s)
