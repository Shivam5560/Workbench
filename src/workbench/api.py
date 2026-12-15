import hashlib
import asyncio
import json
import os
import re
import stat
import sys
import tempfile
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import alerts, commands, limits, machines, placement, report, sdlc, shared
from .handoff import Hub
from .audit import audit_lines
from .linked import LinkedFolder, check_folder, linked_folders, saved, set_access
from .engine.runner import Runner
from .inputs import InputError
from .pipeline import (AGENT_DIRS, AGENT_LABELS, AgentName, Parallel, PipelineError, Step, field_json, flat_steps, list_pipelines,
                       load_pipeline, parse_pipeline_text, slugify_filename, station_numbers)
from .slots import file_diff, plan_slot
from .store import _ACTIVE, TRANSCRIPT_DAYS, Event, Store, retention_loop

DEFAULT_STATIC = Path(__file__).parent / "static"
_GLOBAL_KINDS = ("ask", "answer", "run_status", "step_status", "run_started", "resumed")


_REFUSED = (PipelineError, ValueError, RuntimeError, FileNotFoundError)


@dataclass
class Services:
    store: Store | None = None
    runner: Runner | None = None


class OpenProject(BaseModel):
    path: str


def clean_path(raw: str) -> str:
    """A pasted path without padding or the quotes Explorer's "Copy as path" adds."""
    s = raw.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        s = s[1:-1].strip()
    return s


def _mac_choose(script: str) -> list[str]:
    """macOS: Tk may open a window only on the main thread and kills the server otherwise, so ask Finder's dialog
    through osascript, which works from any thread. [] if cancelled."""
    import subprocess
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
    if r.returncode:
        if "-128" in r.stderr:  # the person pressed Cancel
            return []
        raise RuntimeError(r.stderr.strip() or "the folder dialog failed")
    return [ln for ln in r.stdout.splitlines() if ln]


def pick_folder() -> str | None:
    """Show this machine's folder dialog (Workbench runs locally). None if cancelled; RuntimeError if there is none."""
    if sys.platform == "darwin":
        got = _mac_choose('POSIX path of (choose folder with prompt "Open a folder in Workbench")')
        return str(Path(got[0])) if got else None
    try:
        import tkinter
        from tkinter import filedialog
    except ImportError as e:
        raise RuntimeError("tkinter is not available") from e
    try:
        root = tkinter.Tk()
    except tkinter.TclError as e:
        raise RuntimeError(str(e)) from e
    try:
        root.withdraw()
        root.attributes("-topmost", True)  # above the browser window
        root.update()
        chosen = filedialog.askdirectory(parent=root, title="Open a folder in Workbench", mustexist=True)
    finally:
        root.destroy()
    return str(Path(chosen)) if chosen else None


def pick_files() -> list[str]:
    """Show this machine's file dialog. [] if cancelled; RuntimeError if there is none."""
    if sys.platform == "darwin":
        return [str(Path(p)) for p in _mac_choose(
            'set fs to choose file with prompt "Pick files for this run" with multiple selections allowed\n'
            'set out to ""\nrepeat with f in fs\nset out to out & POSIX path of f & linefeed\nend repeat\nreturn out')]
    try:
        import tkinter
        from tkinter import filedialog
    except ImportError as e:
        raise RuntimeError("tkinter is not available") from e
    try:
        root = tkinter.Tk()
    except tkinter.TclError as e:
        raise RuntimeError(str(e)) from e
    try:
        root.withdraw()
        root.attributes("-topmost", True)
        root.update()
        chosen = filedialog.askopenfilenames(parent=root, title="Pick files for this run")
    finally:
        root.destroy()
    return [str(Path(c)) for c in chosen]


_PICKING = threading.Lock()


DEFAULT_BUDGET_USD = 5.0
PROMPT_FILE_MAX = 64 * 1024  # bytes of a prompt_file the editor shows


class StartRun(BaseModel):
    pipeline_file: str
    title: str
    branch: str | None = None
    budget_usd: float | None = Field(None, gt=0)  # None: the project's default run budget
    inputs: dict[str, Any] = {}
    switch: Literal["ask", "bring", "stash", "commit"] | None = None  # run on `branch` in the project folder itself
    files_from_cli: bool = False  # `workbench run` vouches for its files inputs; honoured only from outside a browser


class Placement(BaseModel):
    query: str = Field(min_length=1, max_length=4000)  # the work, in the person's words
    agent: AgentName = "claude-code"  # which agent decides


class Rerun(BaseModel):
    from_step: str
    note: str | None = Field(None, max_length=20000)  # an iteration: what testing the finished run found


class Answer(BaseModel):
    ask_id: str
    decision: str
    note: str | None = None
    values: dict[str, Any] | None = None


class Budget(BaseModel):
    budget_usd: float = Field(gt=0, le=10000)


class Text(BaseModel):
    text: str


class Message(Text):
    to: str | None = None  # a running subagent's name: the main agent forwards it


class Settings(BaseModel):
    transcript_days: int = Field(strict=True, ge=1, le=3650)


class MachineBody(BaseModel):
    host: str
    folder: str = ""


class SavePipeline(BaseModel):
    file: str | None
    yaml: str
    etag: str | None


class AgentChoice(BaseModel):
    agent: AgentName


class Hook(BaseModel):
    name: str
    kind: Literal["slack", "gchat", "generic"]
    url: str
    events: list[str] = []


class Hooks(BaseModel):
    hooks: list[Hook]


class HookTest(BaseModel):
    name: str


class SharedUrl(BaseModel):
    url: str = Field(max_length=2000)


class Decide(BaseModel):
    project: str
    decision: Literal["approve", "send_back"]
    note: str | None = Field(None, max_length=20000)


class Decline(BaseModel):
    project: str
    note: str | None = Field(None, max_length=20000)


class Accept(BaseModel):
    project: str


class FolderAccess(BaseModel):
    path: str
    access: Literal["ask", "read", "rw", "never"]


def _folder_json(f: LinkedFolder) -> dict:
    return {"path": str(f.path), "shown": f.shown, "name": f.name, "access": f.access, "source": f.source,
            "quote": f.quote}


def _step_json(s: Step) -> dict:
    return {"id": s.id, "name": s.name, "type": s.type, "agent": s.agent, "model": s.model, "effort": s.effort, "prompt": s.prompt, "run": s.run,
            "on_send_back": s.on_send_back, "stage": s.stage, "linked_folders": s.linked_folders,
            "fields": [field_json(f) for f in s.fields],
            **{k: v for k, v in (("context", s.context), ("session", s.session), ("machine", s.machine),
                                         ("prompt_file", s.prompt_file), ("on_fail", s.on_fail),
                                         ("max_attempts", s.max_attempts), ("assign", s.assign), ("when", s.when), ("when_ask", s.when_ask)) if v}}


def _err(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=status)


def _sse(e: Event) -> dict:
    body = {"run_id": e.run_id, "seq": e.seq, "ts": e.ts, "actor": e.actor, "kind": e.kind, "step_id": e.step_id, "data": e.data}
    return {"id": str(e.seq), "event": "message", "data": json.dumps(body)}


def _write_atomic(f: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=f.parent, prefix=f".{f.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as h:
            h.write(data)
        if f.exists():  # mkstemp makes the file 0600; keep the saved file's own mode
            os.chmod(tmp, stat.S_IMODE(f.stat().st_mode))
        os.replace(tmp, f)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _rel(project: Path, f: Path) -> str:
    return f.relative_to(project).as_posix()


def create_app(port: int, services: Services | None = None, static_dir: Path | None = None) -> FastAPI:
    svc = services or Services()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if svc.runner:
            if svc.runner.shared is None:
                svc.runner.shared = Hub(svc.runner)
                alerts.attach(svc.store, svc.runner.bus)
            await svc.runner.recover()
        loops = [asyncio.create_task(retention_loop(svc.store))] if svc.store else []
        if svc.runner:  # the shared database's members and hand-off progress
            loops.append(asyncio.create_task(svc.runner.shared.loop()))
        try:
            yield
        finally:
            for t in loops:
                t.cancel()
            if svc.runner:
                await svc.runner.close()

    app = FastAPI(lifespan=lifespan)
    app.state.services = svc
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    origins = {f"http://{h}" for h in hosts}
    static = Path(static_dir or DEFAULT_STATIC)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.url.path.startswith("/api"):
            # Only this machine, and never another website open in the browser: a page elsewhere can't start runs.
            # The Host check stops DNS rebinding; browsers mark every cross-site request with Origin or Sec-Fetch-Site.
            if request.headers.get("host") not in hosts:
                return _err(403, "bad host")
            origin, site = request.headers.get("origin"), request.headers.get("sec-fetch-site")
            if (origin is not None and origin not in origins) or site in ("cross-site", "same-site"):
                return _err(403, "Workbench only answers its own page.")
            request.state.cli = origin is None and site is None  # not a browser: `workbench run` in a terminal
        return await call_next(request)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, e: StarletteHTTPException):
        return _err(e.status_code, str(e.detail))

    @app.exception_handler(RequestValidationError)
    async def _bad_body(_: Request, e: RequestValidationError):
        first = e.errors()[0]
        return _err(422, f"{'.'.join(str(x) for x in first['loc'][1:])}: {first['msg']}")

    def project_path(key: str) -> Path:
        for p in svc.store.projects():
            if p["key"] == key:
                return Path(p["path"])
        raise HTTPException(404, "unknown project")

    save_locks: dict[str, threading.Lock] = {}  # one per project path; entries are never dropped

    def pipeline_file(project: Path, rel: str) -> tuple[Path, str]:
        """A direct child .yaml of <project>/<agent dir>/pipelines, and that agent's dir name; else 400."""
        root = project.resolve()
        f = (root / rel).resolve()
        for d in AGENT_DIRS.values():
            if f.parent == root / d / "pipelines" and f.suffix == ".yaml":
                return f, d
        raise HTTPException(400, f"not a pipeline file: {rel}")

    def run_row(run_id: int):
        try:
            return svc.store.get_run(run_id)
        except KeyError:
            raise HTTPException(404, "unknown run") from None

    @app.get("/api/health")
    def health():
        return {"ok": True}

    # ---- projects ----

    def project_json(p: dict) -> dict:
        return {"key": p["key"], "path": p["path"], "name": Path(p["path"]).name, "line_index": p["line_index"]}

    @app.get("/api/projects")
    def projects():
        return [project_json(p) for p in svc.store.projects()]

    @app.post("/api/projects")
    def open_project(body: OpenProject):
        raw = clean_path(body.path)
        path = Path(raw).expanduser()
        if not raw or not path.is_dir():
            raise HTTPException(404, f"folder not found: {raw}")
        key, _ = svc.store.add_project(path)
        return project_json(next(p for p in svc.store.projects() if p["key"] == key))

    @app.post("/api/pick-folder")
    async def pick():
        if not _PICKING.acquire(blocking=False):
            raise HTTPException(409, "A folder dialog is already open.")
        try:
            return {"path": await asyncio.to_thread(lambda: pick_folder())}
        except RuntimeError:
            raise HTTPException(501, "No folder dialog on this machine. Type or paste the folder path instead.") from None
        finally:
            _PICKING.release()

    @app.post("/api/pick-files")
    async def pick_many():
        if not _PICKING.acquire(blocking=False):
            raise HTTPException(409, "A file dialog is already open.")
        try:
            paths = await asyncio.to_thread(lambda: pick_files())
        except RuntimeError:
            raise HTTPException(501, "No file dialog on this machine.") from None
        finally:
            _PICKING.release()
        svc.runner.picked.update(str(Path(x).resolve()) for x in paths)
        return {"paths": paths}

    @app.get("/api/projects/{key}/pipelines")
    def pipelines(key: str):
        project = project_path(key)
        ok, bad = list_pipelines(project)
        out = []
        for f, p in ok:
            nos = station_numbers(p)
            steps = []
            for gi, item in enumerate(p.steps):
                par = isinstance(item, Parallel)
                for s in item.parallel if par else [item]:
                    steps.append({
                        "id": s.id, "no": nos[s.id], "name": s.name, "type": s.type,
                        "agent": (s.agent or p.agent) if s.type in ("agent", "action") else None,
                        "parallel_group": gi if par else None, "on_send_back": s.on_send_back, "stage": s.stage})
            out.append({"file": _rel(project, f), "name": p.name, "default": p.default, "agent": p.agent,
                        "inputs": [field_json(f) for f in p.inputs], "steps": steps})
        errors = [{"file": _rel(project, e.path), "line": e.line, "message": e.message} for e in bad]
        return {"pipelines": out, "errors": errors}

    @app.post("/api/projects/{key}/pipelines/sdlc")
    def pipeline_add_sdlc(key: str):
        """Add the SDLC pipeline Workbench ships, and enable for the project the plugins it uses that you have."""
        project = project_path(key)
        with save_locks.setdefault(str(project.resolve()), threading.Lock()):
            try:
                return sdlc.install(project)
            except sdlc.StarterExists as e:
                return _err(409, str(e))
            except sdlc.OutsideProject as e:
                return _err(400, str(e))

    @app.get("/api/projects/{key}/pipelines/file")
    def pipeline_file_get(key: str, path: str):
        project = project_path(key)
        f, _ = pipeline_file(project, path)
        if not f.is_file():
            raise HTTPException(404, f"no such pipeline: {path}")
        raw = f.read_bytes()
        try:
            text = raw.decode("utf-8").replace("\r\n", "\n")
        except UnicodeDecodeError as e:  # load_pipeline's message; opening it editable would lose the bytes
            return JSONResponse({"error": f"cannot read file: {e}", "line": None, "yaml": None}, status_code=422)
        try:
            p = parse_pipeline_text(text, f)
        except PipelineError as e:
            return JSONResponse({"error": e.message, "line": e.line, "yaml": text}, status_code=422)
        steps = [{"parallel": [_step_json(s) for s in i.parallel]} if isinstance(i, Parallel) else _step_json(i)
                 for i in p.steps]
        return {"file": _rel(project.resolve(), f), "yaml": text, "etag": hashlib.sha256(raw).hexdigest(),
                "pipeline": {"name": p.name, "default": p.default, "agent": p.agent,
                             **({} if p.context == "full" else {"context": p.context}),
                             "inputs": [field_json(f) for f in p.inputs], "steps": steps}}

    @app.get("/api/projects/{key}/pipelines/prompt-file")
    def prompt_file_get(key: str, pipeline: str, path: str):
        """A step's prompt_file, for the editor to show: inside the project, text, at most 64 KB."""
        project = project_path(key)
        f, _ = pipeline_file(project, pipeline)
        target = (f.parent / path).resolve()
        if not target.is_relative_to(project.resolve()):
            raise HTTPException(400, f"{path} is outside the project")
        try:
            raw = target.read_bytes()[:PROMPT_FILE_MAX]
        except OSError:
            raise HTTPException(404, f"prompt_file not found: {path}") from None
        return {"text": raw.decode("utf-8", errors="replace")}

    @app.put("/api/projects/{key}/pipelines")
    def pipeline_save(key: str, body: SavePipeline):
        project = project_path(key)
        root = project.resolve()
        try:
            p = parse_pipeline_text(body.yaml, Path(body.file or "pipeline.yaml"))
        except PipelineError as e:
            return JSONResponse({"error": e.message, "line": e.line}, status_code=422)
        data = body.yaml.replace("\r\n", "\n").encode("utf-8")
        with save_locks.setdefault(str(root), threading.Lock()):
            if body.file is not None:
                f, d = pipeline_file(project, body.file)
                if not f.is_file():
                    raise HTTPException(400, f"not a pipeline file: {body.file}")
                if d != AGENT_DIRS[p.agent]:
                    return _err(422, "agent does not match the folder")
                if hashlib.sha256(f.read_bytes()).hexdigest() != body.etag:
                    return _err(409, "This file changed on disk since you opened it.")
                _write_atomic(f, data)
            else:
                f, _ = pipeline_file(project, f"{AGENT_DIRS[p.agent]}/pipelines/{slugify_filename(p.name)}")
                f.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with open(f, "xb") as h:  # a new file: nothing to lose if this is cut short
                        h.write(data)
                except FileExistsError:
                    return _err(409, f"A pipeline named {f.name} already exists.")
        return {"file": _rel(root, f), "etag": hashlib.sha256(data).hexdigest()}

    model_lists: dict[str, tuple[float, list[dict]]] = {}  # asking a CLI takes seconds: keep it ten minutes

    # ---- machines: this computer's own list, shared by every project ----

    def machine_list() -> list[dict]:
        return [asdict(m) for m in machines.all_machines(svc.store).values()]

    @app.get("/api/machines")
    def get_machines():
        return machine_list()

    @app.put("/api/machines/{name}")
    def put_machine(name: str, body: MachineBody):
        try:
            machines.save(svc.store, name, body.host, body.folder)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return machine_list()

    @app.delete("/api/machines/{name}")
    def delete_machine(name: str):
        machines.remove(svc.store, name)
        return machine_list()

    @app.post("/api/machines/{name}/test")
    async def test_machine(name: str):
        m = machines.all_machines(svc.store).get(name)
        if m is None:
            raise HTTPException(404, "unknown machine")
        return await machines.probe(m)

    @app.get("/api/agents/{name}/models")
    async def agent_models(name: str):
        prov = svc.runner.providers.get(name)
        if name not in AGENT_LABELS or prov is None:
            raise HTTPException(404, "unknown agent")
        at, found = model_lists.get(name, (0.0, []))
        if found and time.monotonic() - at < 600:
            return {"models": found, "error": ""}
        try:
            found = await asyncio.wait_for(prov.models(), 30)
        except Exception as e:  # not installed, not logged in, an older CLI: the editor falls back to typing a name
            return {"models": [], "error": str(e) or "it took too long to answer"}
        model_lists[name] = (time.monotonic(), found)
        return {"models": found, "error": ""}

    command_lists: dict[tuple[str, str, str], tuple[float, list[dict]]] = {}

    @app.get("/api/commands")
    async def agent_commands(project: str, agent: str = "claude-code", context: str = "full"):
        """What a prompt box offers after `/` for a project you added (named by key or folder), for one agent."""
        where = next((Path(p["path"]) for p in svc.store.projects() if project in (p["key"], p["path"])), None)
        if where is None:
            raise HTTPException(404, "unknown project")
        if agent not in AGENT_LABELS or context not in ("full", "project", "lean"):
            raise HTTPException(404, "unknown agent or context")
        key = (str(where), agent, context)
        at, found = command_lists.get(key, (0.0, []))
        if found and time.monotonic() - at < 600:
            return {"commands": found, "error": ""}
        try:
            if agent == "claude-code":
                prov = svc.runner.providers.get(agent)
                ask = getattr(prov, "commands", None)  # the fake and demo agents have none
                found = commands.claude_list(await asyncio.wait_for(ask(where, context), 30)) if ask else []
            else:
                found = await asyncio.to_thread(commands.skills_for, agent, where)
        except Exception as e:  # not installed or not signed in: the box still takes typed text
            return {"commands": [], "error": str(e) or "it took too long to answer"}
        command_lists[key] = (time.monotonic(), found)
        return {"commands": found, "error": ""}

    @app.get("/api/agents")
    def agents():
        out = []
        for name, label in AGENT_LABELS.items():
            prov = svc.runner.providers.get(name)
            ok, reason = prov.available() if prov else (False, "")
            out.append({"name": name, "label": label, "available": ok, "reason": "" if ok else reason or "not set up yet"})
        return out

    def agent_of(key: str) -> str:
        """The project's default agent (Decision 3): seeds new pipelines; shown on home and in the sidebar."""
        return svc.store.get_setting(f"agent:{key}", "claude-code")

    @app.get("/api/projects/{key}/settings")
    def project_settings(key: str):
        project = project_path(key)
        return {"agent": agent_of(key), "budget_usd": budget_of(key),
                "linked": [_folder_json(f) for f in linked_folders(svc.store, project)]}

    def budget_of(key: str) -> float:
        """What a run may spend before it stops to ask you; the start form can change it per run."""
        return float(svc.store.get_setting(f"budget:{key}", DEFAULT_BUDGET_USD))

    @app.put("/api/projects/{key}/budget")
    def set_project_budget(key: str, body: Budget):
        project_path(key)
        svc.store.set_setting(f"budget:{key}", body.budget_usd)
        return {"budget_usd": body.budget_usd}

    @app.put("/api/projects/{key}/agent")
    def set_project_agent(key: str, body: AgentChoice):
        project_path(key)
        svc.store.set_setting(f"agent:{key}", body.agent)
        return {"agent": body.agent}

    @app.put("/api/projects/{key}/linked")
    def set_linked(key: str, body: FolderAccess):
        project = project_path(key)
        try:  # a saved folder can be changed even after it is gone from disk (set to never, say)
            have = {f.path for f in saved(svc.store, project)}
            raw = clean_path(body.path)
            path = (project / Path(raw).expanduser()).resolve()
            path = path if path in have else check_folder(project, raw)
        except (ValueError, OSError) as e:
            raise HTTPException(400, str(e)) from e
        return _folder_json(set_access(svc.store, project, path, body.access))

    # ---- alerts: this computer's webhooks for a project ----

    def hooks_json(project: Path) -> dict:
        return {"hooks": alerts.hooks(svc.store, project), "events": list(alerts.EVENTS),
                "default_events": alerts.DEFAULT_EVENTS}

    @app.get("/api/projects/{key}/alerts")
    def get_alerts(key: str):
        return hooks_json(project_path(key))

    @app.put("/api/projects/{key}/alerts")
    def put_alerts(key: str, body: Hooks):
        project = project_path(key)
        try:
            alerts.save_hooks(svc.store, project, [h.model_dump() for h in body.hooks])
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return hooks_json(project)

    @app.post("/api/projects/{key}/alerts/test")
    async def test_alert(key: str, body: HookTest):
        project = project_path(key)
        h = next((x for x in alerts.hooks(svc.store, project) if x["name"] == body.name), None)
        if h is None:
            raise HTTPException(404, "unknown webhook")
        why = await alerts.send(h, f"{project.name} · Workbench test alert. This webhook works.", {"event": "test"})
        return {"ok": not why, "error": why}

    # ---- shared: one database per project for reviews and hand-offs ----

    def shared_json(project: Path) -> dict:
        url = shared.url_of(svc.store, project)
        out = {"url": shared.shown_url(url) if url else "", "set": bool(url), "me": None, "repo": None,
               "members": [], "error": ""}
        try:
            out["me"] = dict(zip(("email", "name"), shared.me(project)))
            out["repo"] = shared.repo_id(project)
            if url:
                db = shared.db_for(url)
                shared.seen(db, out["repo"], out["me"]["email"], out["me"]["name"])
                out["members"] = shared.members(db, out["repo"])
        except shared.SharedError as e:
            out["error"] = str(e)
        return out

    @app.get("/api/projects/{key}/shared")
    async def get_shared(key: str):
        return await asyncio.to_thread(shared_json, project_path(key))

    @app.put("/api/projects/{key}/shared")
    async def put_shared(key: str, body: SharedUrl):
        project = project_path(key)
        url = body.url.strip()
        if url and url == shared.shown_url(shared.url_of(svc.store, project)):
            return await asyncio.to_thread(shared_json, project)  # the page sent back the hidden one
        try:
            if url:
                await asyncio.to_thread(shared.db_for, url)  # refuse a URL that can't be used before saving it
            shared.set_url(svc.store, project, url)
        except (ValueError, shared.SharedError) as e:
            raise HTTPException(400, str(e)) from e
        return await asyncio.to_thread(shared_json, project)

    @app.get("/api/shared/inbox")
    async def inbox():
        return {"requests": await asyncio.to_thread(svc.runner.shared.inbox)}

    @app.post("/api/shared/requests/{rid}/decide")
    async def decide(rid: str, body: Decide):
        try:
            await asyncio.to_thread(svc.runner.shared.decide, project_path(body.project), rid, body.decision, body.note)
        except KeyError:
            raise HTTPException(404, "unknown request") from None
        except (ValueError, shared.SharedError) as e:
            raise HTTPException(409, str(e)) from e
        return {"ok": True}

    @app.post("/api/shared/requests/{rid}/decline")
    async def decline(rid: str, body: Decline):
        try:
            await asyncio.to_thread(svc.runner.shared.decline, project_path(body.project), rid, body.note)
        except KeyError:
            raise HTTPException(404, "unknown request") from None
        except (ValueError, shared.SharedError) as e:
            raise HTTPException(409, str(e)) from e
        return {"ok": True}

    @app.post("/api/shared/requests/{rid}/accept")
    async def accept(rid: str, body: Accept):
        try:
            run_id = await svc.runner.shared.accept(project_path(body.project), rid, budget_of(body.project))
        except KeyError:
            raise HTTPException(404, "unknown request") from None
        except (*_REFUSED, shared.SharedError) as e:
            raise HTTPException(409, getattr(e, "message", None) or str(e)) from e
        return {"run_id": run_id}

    # ---- runs ----

    @app.post("/api/projects/{key}/placement")
    async def place(key: str, body: Placement):
        project = project_path(key)
        prov = svc.runner.providers.get(body.agent)
        ok, why = prov.available() if prov else (False, "not set up yet")
        if not ok:
            raise HTTPException(400, f"{AGENT_LABELS[body.agent]} can't decide: {why}")
        try:
            return await placement.decide(prov, body.agent, project, body.query)
        except (ValueError, RuntimeError) as e:
            raise HTTPException(400, str(e)) from e

    @app.post("/api/projects/{key}/runs")
    async def start_run(key: str, body: StartRun, request: Request):
        project = project_path(key)
        f = (project / body.pipeline_file).resolve()
        if not f.is_relative_to(project.resolve()) or f.suffix != ".yaml" or not f.is_file():
            raise HTTPException(404, f"no such pipeline: {body.pipeline_file}")
        if body.files_from_cli and request.state.cli:  # the person typed these paths in their own terminal
            try:
                kinds = {fld.id: fld.kind for fld in load_pipeline(f).inputs}
            except PipelineError as e:
                raise HTTPException(400, e.message) from e
            for fid, v in body.inputs.items():
                if kinds.get(fid) == "files" and isinstance(v, list):
                    svc.runner.picked.update(str(Path(x).resolve()) for x in v if isinstance(x, str))
        try:
            rid = await svc.runner.start(project, _rel(project.resolve(), f), body.title, body.branch,
                                         body.budget_usd or budget_of(key), body.inputs, switch=body.switch)
        except InputError as e:
            return JSONResponse({"error": str(e), "field": e.field}, 422)
        except (PipelineError, ValueError) as e:
            raise HTTPException(400, getattr(e, "message", None) or str(e)) from e
        return {"run_id": rid, "queue_position": svc.runner.locks.position(rid)}

    @app.get("/api/runs/{run_id}")
    async def run(run_id: int):  # on the loop, not a worker thread: the runner's state is not thread-safe
        run_row(run_id)
        return svc.runner.snapshot(run_id)

    @app.get("/api/runs/{run_id}/events")
    async def events(run_id: int, request: Request, after: int = 0):
        run_row(run_id)
        last = request.headers.get("last-event-id", "")
        seen = int(last) if last.isdigit() else after

        async def stream():
            nonlocal seen
            sub = svc.runner.bus.subscribe(run_id)  # before the replay read: no gap, dedupe by seq
            try:
                for e in svc.store.events(run_id, seen):
                    seen = e.seq
                    yield _sse(e)
                async for e in sub:
                    if e.seq > seen:
                        seen = e.seq
                        yield _sse(e)
            finally:
                await sub.aclose()

        return EventSourceResponse(stream())

    async def ok(coro):
        """Runner refusals (ValueError) and a pipeline or folder that can't be opened are state conflicts: 409."""
        try:
            await coro
        except _REFUSED as e:
            raise HTTPException(409, getattr(e, "message", None) or str(e)) from e
        return {"ok": True}

    @app.post("/api/runs/{run_id}/answer")
    async def answer(run_id: int, body: Answer):
        run_row(run_id)
        try:
            await svc.runner.answer(run_id, body.ask_id, body.decision, body.note, body.values)
        except KeyError:
            raise HTTPException(404, "unknown ask") from None
        except InputError as e:
            return JSONResponse({"error": str(e), "field": e.field}, 422)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        return {"ok": True}

    @app.post("/api/runs/{run_id}/steps/{step}/messages")
    async def message(run_id: int, step: str, body: Message):
        run_row(run_id)
        return await ok(svc.runner.message(run_id, step, body.text, body.to))

    @app.post("/api/runs/{run_id}/steps/{step}/subagents/{task}/stop")
    async def stop_subagent(run_id: int, step: str, task: str):
        run_row(run_id)
        return await ok(svc.runner.stop_subagent(run_id, step, task))

    @app.post("/api/runs/{run_id}/steps/{step}/follow-up")
    async def follow_up(run_id: int, step: str, body: Text):
        run_row(run_id)
        return await ok(svc.runner.follow_up(run_id, step, body.text))

    @app.post("/api/runs/{run_id}/resume-from")
    async def resume_from(run_id: int):
        run_row(run_id)
        return await ok(svc.runner.resume_from(run_id))

    @app.post("/api/runs/{run_id}/again")
    async def again(run_id: int):
        run_row(run_id)
        try:
            rid = await svc.runner.run_again(run_id)
        except _REFUSED as e:
            raise HTTPException(409, getattr(e, "message", None) or str(e)) from e
        return {"run_id": rid, "queue_position": svc.runner.locks.position(rid)}

    @app.post("/api/runs/{run_id}/rerun")
    async def rerun(run_id: int, body: Rerun):
        run_row(run_id)
        try:
            rid = await svc.runner.rerun_from(run_id, body.from_step, body.note)
        except _REFUSED as e:
            raise HTTPException(409, getattr(e, "message", None) or str(e)) from e
        return {"run_id": rid, "queue_position": svc.runner.locks.position(rid)}

    @app.post("/api/runs/{run_id}/{action}")
    async def control(run_id: int, action: str):
        if action not in ("pause", "resume", "stop"):
            raise HTTPException(404, "Not Found")
        run_row(run_id)
        return await ok(getattr(svc.runner, action)(run_id))

    @app.get("/api/runs/{run_id}/audit")
    async def audit(run_id: int):
        run_row(run_id)
        return audit_lines(svc.store.events(run_id), svc.runner.snapshot(run_id)["steps"])

    @app.get("/api/events")
    async def all_events():
        async def stream():
            sub = svc.runner.bus.subscribe_all()
            try:
                async for e in sub:
                    if e.kind in _GLOBAL_KINDS:
                        yield _sse(e)
            finally:
                await sub.aclose()

        return EventSourceResponse(stream(), ping=15)

    @app.get("/api/limits")
    async def plan_limits(agents: str | None = None):
        """?agents=claude-code,codex: only those (a pipeline's agents); otherwise every agent."""
        return await asyncio.to_thread(limits.read, agents.split(",") if agents else None)

    @app.get("/api/settings")
    def get_settings():
        return {"transcript_days": svc.store.get_setting(TRANSCRIPT_DAYS, 30)}

    @app.put("/api/settings")
    def put_settings(body: Settings):
        svc.store.set_setting(TRANSCRIPT_DAYS, body.transcript_days)
        return {"transcript_days": body.transcript_days}

    @app.get("/api/projects/{key}/runs")
    async def project_runs(key: str):
        project = project_path(key)
        return {"runs": [svc.runner.summary(r.id) for r in svc.store.runs(project)[:100]],
                "storage_bytes": svc.store.storage_bytes(project),
                "transcript_days": svc.store.get_setting(TRANSCRIPT_DAYS, 30)}

    audits: dict[int, tuple[tuple, list[dict]]] = {}  # per run: (what it was built from, its audit lines)

    @app.get("/api/home")
    async def home():
        projects = svc.store.projects()
        names = {p["path"]: Path(p["path"]).name for p in projects}
        git = {p["path"]: any((d / ".git").exists() for d in (Path(p["path"]), *Path(p["path"]).parents))
               for p in projects}
        lines = []
        for p in projects:
            path = Path(p["path"])
            runs = svc.store.runs(path)  # newest first
            pick = (next((r for r in runs if r.status == "waiting"), None)
                    or next((r for r in runs if r.status in _ACTIVE), None) or (runs[0] if runs else None))
            ok_, _ = list_pipelines(path)
            lines.append({"key": p["key"], "name": names[p["path"]], "path": p["path"], "line_index": p["line_index"],
                          "git": git[p["path"]], "agent": agent_of(p["key"]),
                          "pipelines": [{"file": _rel(path, f), "name": pl.name, "default": pl.default,
                                         "agent": pl.agent, "agents": sorted({  # every agent its steps use
                                             st.agent or pl.agent or agent_of(p["key"]) for st in flat_steps(pl)
                                             if st.type in ("agent", "action")})} for f, pl in ok_],
                          "run": svc.runner.summary(pick.id) if pick else None})
        recent = []
        for r in svc.store.recent_runs(10):
            steps = svc.runner.snapshot(r.id)["steps"]
            mark = (svc.runner.fold(r.id).seq, tuple((s["id"], s["name"]) for s in steps))
            if audits.get(r.id, (None,))[0] != mark:  # rebuilt only when the run, or its station names, changed
                audits[r.id] = (mark, audit_lines(svc.store.events(r.id), steps))
            recent += [{**x, "project": names.get(r.project_path)} for x in audits[r.id][1]]
        for p in projects:
            tail = "" if git[p["path"]] else " (no git repository, which is fine)"
            recent.append({"ts": p["first_opened"], "cls": "sys", "who": "Workbench", "note": None,
                           "text": f"Opened {names[p['path']]}{tail}", "project": names[p["path"]]})
        return {"lines": lines, "recent": sorted(recent, key=lambda x: -x["ts"])[:8]}

    @app.get("/api/runs/{run_id}/report")
    async def run_report(run_id: int):
        run_row(run_id)
        snap = svc.runner.snapshot(run_id)
        md, used = await asyncio.to_thread(report.render, svc.store, snap)
        return {"markdown": md, "template": used}

    @app.get("/api/runs/{run_id}/diff")
    async def run_diff(run_id: int, path: str):
        row = run_row(run_id)
        project = Path(row.project_path)
        try:
            slot = await asyncio.to_thread(plan_slot, project, row.branch)
            return {"path": path, "diff": await asyncio.to_thread(file_diff, slot, project, path)}
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/runs/{run_id}/steps/{step}/transcript")
    def transcript(run_id: int, step: str, after: int = 0):
        run_row(run_id)
        try:
            return svc.store.transcript(run_id, step, max(after, 0))
        except ValueError as e:
            raise HTTPException(400, str(e)) from e

    if static.is_dir():
        root = static.resolve()

        @app.get("/{path:path}")
        def spa(path: str):
            if path.startswith("api/") or path == "api":
                raise HTTPException(404)
            f = (root / path).resolve()
            if f.is_file() and f.is_relative_to(root):
                # built asset names carry a content hash, so the browser may keep them for good
                keep = "public, max-age=31536000, immutable" if f.parent == root / "assets" else "no-cache"
                return FileResponse(f, headers={"Cache-Control": keep})
            return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})

    return app
