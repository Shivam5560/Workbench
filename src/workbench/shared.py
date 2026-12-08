"""Shared state for a team: reviews and hand-offs between teammates, through one database per project.

Everything else stays on each computer. A project opts in with a database URL in Project settings (saved on this
computer, never in the repo): Postgres (`postgresql://…`, e.g. Supabase or Neon), or `sqlite:///path` for trying it
alone. Teammates are matched by the repo's git remote, and each person is their `git config user.email`.

Only what another person must see or act on goes in the database: the request, the run report and step outputs,
and the answer. Transcripts, sessions, costs and secrets stay local. Code travels through the git remote: the work
is committed (secret files left out) and pushed to the run's branch before a teammate is asked."""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from workbench.paths import project_key
from workbench.security import is_secret_path, redact
from workbench.slots import _git
from workbench.store import Store

POLL_S = 10.0
OPEN = "open"
FINAL = ("done", "failed", "declined", "approved", "sent_back", "withdrawn")

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS wb_members(repo TEXT NOT NULL, email TEXT NOT NULL, name TEXT, "
    "seen_at DOUBLE PRECISION, PRIMARY KEY(repo, email))",
    "CREATE TABLE IF NOT EXISTS wb_requests(id TEXT PRIMARY KEY, repo TEXT NOT NULL, kind TEXT NOT NULL, "
    "status TEXT NOT NULL, from_email TEXT, from_name TEXT, to_email TEXT, title TEXT, step_id TEXT, "
    "payload TEXT, reply TEXT, created_at DOUBLE PRECISION, updated_at DOUBLE PRECISION)",
)


class SharedError(Exception):
    """Shared can't be used: not set up, no git identity or remote, or the database can't be reached."""


# ---- this computer's settings ----

def _key(project: Path | str) -> str:
    return f"shared:{project_key(Path(project))}"


def url_of(store: Store, project: Path | str) -> str:
    return store.get_setting(_key(project), {}).get("url", "")


def set_url(store: Store, project: Path | str, url: str) -> None:
    url = url.strip()
    if url and not url.startswith(("postgresql://", "postgres://", "sqlite:///")):
        raise ValueError("The database URL starts with postgresql:// (or sqlite:/// to try it alone).")
    store.set_setting(_key(project), {"url": url} if url else {})


def shown_url(url: str) -> str:
    return redact(url)  # the password part, for the page


# ---- who and where ----

def me(project: Path) -> tuple[str, str]:
    """(email, name) from git config; the email is the person's id."""
    email = _git(project, "config", "user.email", check=False).stdout.strip().lower()
    name = _git(project, "config", "user.name", check=False).stdout.strip()
    if not email:
        raise SharedError("Set your git email first: git config user.email you@company.com")
    return email, name or email.split("@")[0]


def repo_id(project: Path) -> str:
    """The git remote, the same for every clone: github.com/org/repo."""
    url = _git(project, "remote", "get-url", "origin", check=False).stdout.strip()
    if not url:
        raise SharedError("This project has no git remote named origin, so teammates can't share it.")
    url = re.sub(r"^[a-z+]+://", "", url)
    url = re.sub(r"^[^@/]+@", "", url)
    url = re.sub(r"^([^/:]+):(?!\d+/)", r"\1/", url)  # scp syntax host:org/repo
    url = re.sub(r":\d+/", "/", url)
    return re.sub(r"\.git/?$", "", url).rstrip("/").lower()


def same(a: str | None, b: str | None) -> bool:
    return bool(a) and bool(b) and a.strip().lower() == b.strip().lower()


# ---- code through the remote ----

def push_work(cwd: Path, message: str) -> str:
    """Commit the run's changes (never secret files) and push the branch. Returns the branch."""
    branch = _git(cwd, "branch", "--show-current", check=False).stdout.strip()
    if not branch:
        raise SharedError("The run isn't on a branch, so its work can't be handed on. Run it on a branch.")
    default = _git(cwd, "symbolic-ref", "--short", "refs/remotes/origin/HEAD", check=False).stdout.strip()
    if default.split("/", 1)[-1] == branch or branch in ("main", "master"):
        raise SharedError(f"The run is on {branch}. Hand-offs push the work, so run it on its own branch.")
    _git(cwd, "add", "-u")
    new = [f for f in _git(cwd, "ls-files", "-o", "--exclude-standard").stdout.splitlines()
           if f and not is_secret_path(f)]
    if new:
        _git(cwd, "add", "--", *new)
    if _git(cwd, "diff", "--cached", "--quiet", check=False).returncode == 1:
        _git(cwd, "commit", "-m", message)
    _git(cwd, "push", "-u", "origin", f"HEAD:refs/heads/{branch}")
    return branch


def fetch_branch(project: Path, branch: str) -> None:
    """Bring a teammate's pushed branch here, fast-forward only (local work is never thrown away)."""
    _git(project, "fetch", "origin", branch)
    have = _git(project, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}", check=False).returncode == 0
    if not have:
        _git(project, "branch", "--track", branch, f"origin/{branch}")
        return
    where = None
    for line in _git(project, "worktree", "list", "--porcelain").stdout.splitlines():
        if line.startswith("worktree "):
            path = line[9:]
        elif line == f"branch refs/heads/{branch}":
            where = path
    if where:
        _git(Path(where), "merge", "--ff-only", f"origin/{branch}")
    else:
        _git(project, "fetch", "origin", f"{branch}:{branch}")


def pull_work(cwd: Path, branch: str) -> None:
    _git(cwd, "pull", "--ff-only", "origin", branch)


# ---- the database ----

class DB:
    """One connection per URL, reopened after an error. SQL is written with ? and works on both."""

    def __init__(self, url: str):
        self.url, self._conn, self._lock = url, None, threading.Lock()
        self.pg = not url.startswith("sqlite:///")

    def _open(self):
        if self.pg:
            try:
                import psycopg
            except ImportError as e:  # pragma: no cover - a dependency
                raise SharedError("psycopg is not installed") from e
            try:
                return psycopg.connect(self.url, autocommit=True, connect_timeout=10)
            except psycopg.Error as e:
                raise SharedError(f"Can't reach the database: {str(e).splitlines()[0] if str(e) else e.__class__.__name__}") from e
        c = sqlite3.connect(self.url[len("sqlite:///"):], check_same_thread=False, isolation_level=None, timeout=10)
        c.row_factory = sqlite3.Row
        return c

    def q(self, sql: str, args: tuple = ()) -> list[dict]:
        with self._lock:
            for attempt in (0, 1):
                if self._conn is None:
                    self._conn = self._open()
                try:
                    if self.pg:
                        with self._conn.cursor() as cur:
                            cur.execute(sql.replace("?", "%s"), args)
                            if cur.description is None:
                                return []
                            cols = [d.name for d in cur.description]
                            return [dict(zip(cols, r)) for r in cur.fetchall()]
                    return [dict(r) for r in self._conn.execute(sql, args).fetchall()]
                except Exception as e:
                    try:
                        self._conn.close()
                    except Exception:
                        pass
                    self._conn = None
                    if attempt or not self.pg:
                        raise SharedError(f"The shared database failed: {str(e).splitlines()[0] if str(e) else e}") from e
        return []

    def setup(self) -> None:
        for s in _SCHEMA:
            self.q(s)


_dbs: dict[str, DB] = {}


def db_for(url: str) -> DB:
    if url not in _dbs:
        d = DB(url)
        d.setup()
        _dbs[url] = d
    return _dbs[url]


def _row(r: dict) -> dict:
    return {**r, "payload": json.loads(r.get("payload") or "{}"), "reply": json.loads(r.get("reply") or "{}")}


def seen(db: DB, repo: str, email: str, name: str) -> None:
    now = time.time()
    if db.q("SELECT 1 AS x FROM wb_members WHERE repo=? AND email=?", (repo, email)):
        db.q("UPDATE wb_members SET name=?, seen_at=? WHERE repo=? AND email=?", (name, now, repo, email))
    else:  # ponytail: two first sightings at once can both insert; the primary key rejects one, the next tick fixes it
        db.q("INSERT INTO wb_members(repo, email, name, seen_at) VALUES(?,?,?,?)", (repo, email, name, now))


def members(db: DB, repo: str) -> list[dict]:
    return db.q("SELECT email, name, seen_at FROM wb_members WHERE repo=? ORDER BY name", (repo,))


def create(db: DB, repo: str, kind: str, frm: tuple[str, str], to: str, title: str, step_id: str,
           payload: dict) -> str:
    rid, now = uuid.uuid4().hex, time.time()
    db.q("INSERT INTO wb_requests(id, repo, kind, status, from_email, from_name, to_email, title, step_id, payload, "
         "reply, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
         (rid, repo, kind, OPEN, frm[0], frm[1], to.lower(), title, step_id, json.dumps(payload), "{}", now, now))
    return rid


def get(db: DB, rid: str) -> dict | None:
    rows = db.q("SELECT * FROM wb_requests WHERE id=?", (rid,))
    return _row(rows[0]) if rows else None


def update(db: DB, rid: str, status: str | None = None, reply: dict | None = None,
           only_if: tuple[str, ...] | None = None) -> bool:
    """Merge `reply` in and set `status`; with only_if, only when the status is one of those. True if changed."""
    r = get(db, rid)
    if r is None or (only_if and r["status"] not in only_if):
        return False
    merged = {**r["reply"], **(reply or {})}
    db.q("UPDATE wb_requests SET status=?, reply=?, updated_at=? WHERE id=?",
         (status or r["status"], json.dumps(merged), time.time(), rid))
    return True


def inbox(db: DB, repo: str, email: str) -> list[dict]:
    rows = db.q("SELECT * FROM wb_requests WHERE repo=? AND to_email=? AND status IN ('open','accepted') "
                "ORDER BY created_at", (repo, email))
    return [_row(r) for r in rows]


def sent(db: DB, repo: str, email: str) -> list[dict]:
    rows = db.q("SELECT * FROM wb_requests WHERE repo=? AND from_email=? AND status IN ('open','accepted') "
                "ORDER BY created_at", (repo, email))
    return [_row(r) for r in rows]


def public(r: dict) -> dict[str, Any]:
    """A request as the page sees it."""
    p = r["payload"]
    return {"id": r["id"], "kind": r["kind"], "status": r["status"], "from_email": r["from_email"],
            "from_name": r["from_name"], "to_email": r["to_email"], "title": r["title"], "step_id": r["step_id"],
            "steps": p.get("step_names") or [], "branch": p.get("branch"), "pipeline_file": p.get("pipeline_file"),
            "run": p.get("run"), "note": p.get("note"), "report": p.get("report", ""), "created_at": r["created_at"],
            "can_send_back": bool(p.get("can_send_back")),
            "reply": {k: v for k, v in r["reply"].items() if k in ("run", "progress", "note", "error")}}
