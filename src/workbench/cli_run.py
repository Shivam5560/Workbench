"""`workbench run`: start a run on the Workbench that is already running, and follow it if asked."""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from .paths import app_home
from .pipeline import AGENT_DIRS, Pipeline, PipelineError, load_pipeline

NOT_RUNNING = "Workbench isn't running. Start it with: workbench"
SERVER_FILE = "server.json"
POLL_S = 2.0
LIST_KINDS = ("multichoice", "links", "files")
_ENDED = ("done", "failed", "stopped")


class ApiError(Exception):
    pass


def server_file() -> Path:
    return app_home() / SERVER_FILE


def _read_server() -> dict | None:
    """The running server's url and tokens, or None when there is none (no file, or nothing answers there)."""
    try:
        srv = json.loads(server_file().read_text(encoding="utf-8"))
        _call(srv, "GET", "/api/health")
    except (OSError, ValueError, KeyError, ApiError):
        return None
    return srv


def _call(srv: dict, method: str, path: str, body: dict | None = None) -> dict:
    req = urllib.request.Request(srv["url"] + path, json.dumps(body).encode() if body is not None else None,
                                 {"x-workbench-token": srv["cli_token"], "content-type": "application/json"},
                                 method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            msg = json.load(e).get("error") or str(e)
        except ValueError:
            msg = str(e)
        raise ApiError(msg) from None
    except (urllib.error.URLError, OSError) as e:
        raise ApiError(str(e)) from None


def find_pipeline(project: Path, name: str) -> Path | None:
    p = Path(name).expanduser()
    for f in [p if p.is_absolute() else Path.cwd() / p, project / p]:
        if f.is_file() and f.suffix == ".yaml":
            return f.resolve()
    file = name if name.endswith(".yaml") else name + ".yaml"
    for d in AGENT_DIRS.values():
        f = project / d / "pipelines" / file
        if f.is_file():
            return f.resolve()
    return None


def parse_inputs(p: Pipeline, pairs: list[str], cwd: Path) -> dict:
    """KEY=VALUE pairs into start values: list kinds collect repeats, yesno is a bool, files are absolute paths."""
    fields = {f.id: f for f in p.inputs}
    out: dict = {}
    for pair in pairs:
        key, sep, val = pair.partition("=")
        f = fields.get(key)
        if not sep or f is None:
            raise ValueError(f"No input called {key} in {p.name}.")
        if f.kind == "files":
            val = str((cwd / val).expanduser().resolve())
        if f.kind == "yesno":
            if val.lower() not in ("yes", "no", "true", "false"):
                raise ValueError(f"{key} takes yes or no.")
            out[key] = val.lower() in ("yes", "true")
        elif f.kind in LIST_KINDS:
            out.setdefault(key, []).append(val)
        else:
            out[key] = val
    return out


def _follow(srv: dict, rid: int, link: str) -> int:
    shown: dict[str, str] = {}
    asked: set[str] = set()
    while True:
        snap = _call(srv, "GET", f"/api/runs/{rid}")
        for s in snap["steps"]:
            if s["status"] in ("done", "failed") and shown.get(s["id"]) != s["status"]:
                print(f"{s['no']} {s['name']}: {s['status']}", flush=True)
            shown[s["id"]] = s["status"]
        for a in snap["pending"]:
            if a["ask_id"] not in asked:
                asked.add(a["ask_id"])
                print(f"Needs you: {link}", flush=True)
        status = snap["run"]["status"]
        if status in _ENDED:
            print(f"Run {rid} {status}.", flush=True)
            return 0 if status == "done" else 1
        time.sleep(POLL_S)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="workbench run", description="Start a run on the Workbench that is running.")
    ap.add_argument("pipeline", help="pipeline name (jira-to-mr) or .yaml path")
    ap.add_argument("project", nargs="?", default=".", help="project folder (default: this folder)")
    ap.add_argument("--input", action="append", default=[], metavar="KEY=VALUE", help="a start value; repeat for lists")
    ap.add_argument("--title")
    ap.add_argument("--branch")
    ap.add_argument("--budget", type=float, metavar="USD")
    ap.add_argument("--wait", action="store_true", help="follow the run; exit 0 done, 1 failed or stopped")
    a = ap.parse_args(argv)
    srv = _read_server()
    if srv is None:
        print(NOT_RUNNING, file=sys.stderr)
        return 2
    project = Path(a.project).expanduser().resolve()
    f = find_pipeline(project, a.pipeline)
    if f is None or not f.is_relative_to(project):
        print(f"No pipeline called {a.pipeline} in {project}.", file=sys.stderr)
        return 2
    try:
        p = load_pipeline(f)
        inputs = parse_inputs(p, a.input, Path.cwd())
        key = _call(srv, "POST", "/api/projects", {"path": str(project)})["key"]
        body = {"pipeline_file": f.relative_to(project).as_posix(), "title": a.title or p.name, "branch": a.branch,
                "budget_usd": a.budget, "inputs": inputs, "files_from_cli": True}
        rid = _call(srv, "POST", f"/api/projects/{key}/runs", body)["run_id"]
    except (PipelineError, ValueError, ApiError) as e:
        print(getattr(e, "message", None) or str(e), file=sys.stderr)
        return 2
    link = f"{srv['url']}/?t={srv['token']}"
    print(f"Run {rid} started: {link}", flush=True)
    if not a.wait:
        return 0
    try:
        return _follow(srv, rid, link)
    except ApiError as e:
        print(f"Lost Workbench: {e}", file=sys.stderr)
        return 2
