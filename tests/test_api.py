import json
import os
import socket
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
import yaml
from fastapi.testclient import TestClient

from workbench.api import Services, create_app
from workbench.bus import EventBus
from workbench.engine.runner import Runner
from workbench.paths import project_key
from workbench.pipeline import PipelineError
from workbench.providers.base import AgentEvent, StepResult
from workbench.providers.fake import FakeProvider
from workbench.slots import SlotLocks
from workbench.store import Store

TOKEN = "tok"
PIPE = ".claude/pipelines/p.yaml"
STEPS = [
    {"id": "a", "name": "A", "type": "agent", "prompt": "do a"},
    {"id": "g", "name": "G", "type": "gate", "on_send_back": "a"},
    {"parallel": [{"id": "x", "name": "X", "type": "agent", "prompt": "x"},
                  {"id": "y", "name": "Y", "type": "agent", "prompt": "y"}]},
]


def _services(home, fake):
    store = Store(home)
    return Services(store, Runner(store, {"claude-code": fake}, SlotLocks(), EventBus(), home / "checkpoints.sqlite"))


@pytest.fixture
def fake():
    return FakeProvider({"a": [AgentEvent("text", {"text": "one"}), AgentEvent("text", {"text": "two"}),
                               StepResult(True, "s-a", 0.01, 5, "ok")]})


@pytest.fixture
def project(tmp_path):
    p = (tmp_path / "my project").resolve()
    (p / ".claude/pipelines").mkdir(parents=True)
    (p / PIPE).write_text(yaml.safe_dump({"name": "Jira to MR", "default": True, "steps": STEPS}), encoding="utf-8")
    return p


@pytest.fixture
def api(home, fake):
    """TestClient with lifespan (runner recover/close) and the guard headers pre-set."""
    app = create_app(4567, _services(home, fake))
    with TestClient(app, base_url="http://127.0.0.1:4567", headers={"X-Workbench-Token": TOKEN}) as c:
        yield c


def open_project(api, path):
    r = api.post("/api/projects", json={"path": str(path)})
    assert r.status_code == 200, r.text
    return r.json()


def test_open_missing_folder_is_404(api, tmp_path):
    r = api.post("/api/projects", json={"path": str(tmp_path / "nope")})
    assert r.status_code == 404 and "error" in r.json()


def test_projects_are_listed_with_line_index(api, tmp_path):
    for n in "ab":
        (tmp_path / n).mkdir()
    a = open_project(api, tmp_path / "a")
    b = open_project(api, tmp_path / "b")
    assert (a["line_index"], b["line_index"]) == (0, 1) and a["key"] == project_key(tmp_path / "a")
    listed = api.get("/api/projects").json()
    assert sorted((p["name"], p["line_index"]) for p in listed) == [("a", 0), ("b", 1)]
    assert api.get("/api/projects/nokey/pipelines").status_code == 404


def test_list_pipelines_skips_broken_file(api, project):
    (project / ".claude/pipelines/bad.yaml").write_text("name: x\nsteps:\n  - id: a\n    type: agnt\n")
    (project / ".claude/pipelines/latin.yaml").write_bytes(b"name: caf\xc0\n")
    key = open_project(api, project)["key"]
    r = api.get(f"/api/projects/{key}/pipelines").json()
    assert [p["name"] for p in r["pipelines"]] == ["Jira to MR"]
    errs = {e["file"]: e["line"] for e in r["errors"]}
    assert errs == {".claude/pipelines/bad.yaml": 4, ".claude/pipelines/latin.yaml": None}
    assert all("message" in e for e in r["errors"])
    p = r["pipelines"][0]
    assert (p["file"], p["default"], p["agent"]) == (PIPE, True, "claude-code")
    assert p["steps"] == [
        {"id": "a", "no": "01", "name": "A", "type": "agent", "agent": "claude-code", "parallel_group": None,
         "on_send_back": None, "stage": None},
        {"id": "g", "no": "02", "name": "G", "type": "gate", "agent": None, "parallel_group": None,
         "on_send_back": "a", "stage": None},
        {"id": "x", "no": "03", "name": "X", "type": "agent", "agent": "claude-code", "parallel_group": 2,
         "on_send_back": None, "stage": None},
        {"id": "y", "no": "04", "name": "Y", "type": "agent", "agent": "claude-code", "parallel_group": 2,
         "on_send_back": None, "stage": None},
    ]


def start(api, project, **kw):
    key = open_project(api, project)["key"]
    r = api.post(f"/api/projects/{key}/runs", json={"pipeline_file": PIPE, "title": "t", **kw})
    assert r.status_code == 200, r.text
    return r.json()


def wait_gate(api, rid):
    for _ in range(500):
        s = api.get(f"/api/runs/{rid}").json()
        g = next((a for a in s["pending"] if a["kind"] == "gate"), None)
        if g:
            return s, g
        time.sleep(0.02)
    raise AssertionError("no gate")


def test_start_run_snapshot_answer_and_transcript(api, project):
    out = start(api, project)
    rid = out["run_id"]
    assert out["queue_position"] == 0
    snap, gate = wait_gate(api, rid)
    assert [(s["id"], s["status"]) for s in snap["steps"]][:2] == [("a", "done"), ("g", "ask")]
    assert snap["steps"][0]["prompt"] == "do a"
    bad = api.post(f"/api/runs/{rid}/answer", json={"ask_id": gate["ask_id"], "decision": "nope"})
    assert bad.status_code == 400
    ok = api.post(f"/api/runs/{rid}/answer", json={"ask_id": gate["ask_id"], "decision": "approve", "note": "ok"})
    assert ok.status_code == 200
    tr = api.get(f"/api/runs/{rid}/steps/a/transcript").json()
    assert [e["text"] for e in tr if e["kind"] == "text"] == ["one", "two"]
    assert api.get("/api/runs/999").status_code == 404


def test_start_run_rejects_bad_pipeline_file(api, project, tmp_path):
    key = open_project(api, project)["key"]
    (tmp_path / "outside.yaml").write_text(yaml.safe_dump({"name": "o", "steps": STEPS[:1]}))
    for bad in ("../outside.yaml", "nope.yaml", str(tmp_path / "outside.yaml")):
        r = api.post(f"/api/projects/{key}/runs", json={"pipeline_file": bad, "title": "t"})
        assert r.status_code in (400, 404), (bad, r.status_code)
    (project / ".claude/pipelines/bad.yaml").write_text("name: x\nsteps:\n  - id: a\n    type: agnt\n")
    r = api.post(f"/api/projects/{key}/runs", json={"pipeline_file": ".claude/pipelines/bad.yaml", "title": "t"})
    assert r.status_code == 400 and "type" in r.json()["error"]


def test_answer_unknown_ask_is_404(api, project):
    rid = start(api, project)["run_id"]
    assert api.post(f"/api/runs/{rid}/answer", json={"ask_id": "nope", "decision": "approve"}).status_code == 404


def test_message_to_idle_step_is_409(api, project):
    rid = start(api, project)["run_id"]
    wait_gate(api, rid)
    for step in ("a", "g"):
        r = api.post(f"/api/runs/{rid}/steps/{step}/messages", json={"text": "hi"})
        assert r.status_code == 409 and "not running" in r.json()["error"]
    assert api.post("/api/runs/999/steps/a/messages", json={"text": "hi"}).status_code == 404


def test_follow_up_pause_resume_stop(api, project):
    rid = start(api, project)["run_id"]
    wait_gate(api, rid)
    assert api.post(f"/api/runs/{rid}/steps/a/follow-up", json={"text": "why?"}).status_code == 200
    assert api.post(f"/api/runs/{rid}/steps/g/follow-up", json={"text": "?"}).status_code == 409
    assert api.post(f"/api/runs/{rid}/pause").status_code == 200
    assert api.get(f"/api/runs/{rid}").json()["run"]["status"] == "paused"
    assert api.post(f"/api/runs/{rid}/resume").status_code == 200
    assert api.post(f"/api/runs/{rid}/stop").status_code == 200
    assert api.get(f"/api/runs/{rid}").json()["run"]["status"] == "stopped"
    assert api.post(f"/api/runs/{rid}/pause").status_code == 409  # no longer active


def test_errors_and_guard_are_json_error(api, client_factory):
    assert api.get("/api/nope").json() == {"error": "Not Found"}
    r = api.post("/api/projects", json={})
    assert r.status_code == 422 and isinstance(r.json()["error"], str)
    r = client_factory(port=4567).get("/api/health", headers={"host": "127.0.0.1:4567", "origin": "https://evil.example"})
    assert r.status_code == 403 and set(r.json()) == {"error"}


def test_other_websites_are_refused_but_the_page_and_terminal_are_not(client_factory, home, fake):
    c = client_factory(port=4567, services=_services(home, fake))
    h = {"host": "127.0.0.1:4567"}
    assert c.get("/api/health", headers=h).status_code == 200  # a terminal: no Origin, no Sec-Fetch-Site
    assert c.get("/api/health", headers={**h, "origin": "http://127.0.0.1:4567", "sec-fetch-site": "same-origin"}).status_code == 200
    assert c.get("/api/health", headers={**h, "origin": "http://localhost:4567"}).status_code == 200
    assert c.get("/api/health", headers={**h, "origin": "http://127.0.0.1:5173"}).status_code == 403  # another local port
    assert c.post("/api/projects", json={"path": "/"}, headers={**h, "origin": "https://evil.example"}).status_code == 403
    assert c.get("/api/events", headers={**h, "sec-fetch-site": "cross-site"}).status_code == 403  # a link or form elsewhere
    assert c.get("/api/runs/1/events", headers={"host": "evil:4567"}).status_code == 403  # Host still checked


# ---- SSE over a real server: TestClient buffers whole responses, so streaming needs the real thing ----


class Live:
    def __init__(self, svc):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.svc = svc
        cfg = uvicorn.Config(create_app(self.port, svc), host="127.0.0.1", port=self.port,
                             log_level="error", loop="asyncio")
        self.server = uvicorn.Server(cfg)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def __enter__(self):
        self.thread.start()
        for _ in range(500):
            if self.server.started:
                break
            time.sleep(0.02)
        self.http = httpx.Client(base_url=f"http://127.0.0.1:{self.port}", headers={"X-Workbench-Token": TOKEN},
                                 timeout=10)
        return self

    def __exit__(self, *a):
        self.http.close()
        self.server.should_exit = True
        self.thread.join(10)


def read_events(lines, until=lambda e: False, limit=100):
    """Parse SSE lines (one iterator per response) into [(id, event_dict)] until `until(event)` or `limit`."""
    out, cur = [], {}
    for line in lines:
        if line == "":
            if "data" in cur:
                out.append((int(cur["id"]), json.loads(cur["data"])))
                if until(out[-1][1]) or len(out) >= limit:
                    return out
            cur = {}
        elif not line.startswith(":"):
            k, _, v = line.partition(":")
            cur[k] = v.lstrip(" ")
    return out


def test_start_run_and_stream_replays_from_last_event_id(home, fake, project):
    with Live(_services(home, fake)) as live:
        http = live.http
        key = http.post("/api/projects", json={"path": str(project)}).json()["key"]
        rid = http.post(f"/api/projects/{key}/runs", json={"pipeline_file": PIPE, "title": "t"}).json()["run_id"]
        # first connect (no header, token as ?t=): everything up to the gate ask; the stream stays open
        with http.stream("GET", f"/api/runs/{rid}/events", params={"t": TOKEN}, headers={"X-Workbench-Token": ""}) as r:
            assert r.headers["content-type"].startswith("text/event-stream")
            lines = r.iter_lines()
            first = read_events(lines, until=lambda e: e["kind"] == "ask")
        ids = [i for i, _ in first]
        assert ids == list(range(1, len(ids) + 1)) and all(e["seq"] == i for i, e in first)
        assert {"run_started", "text"} <= {e["kind"] for _, e in first}
        gate = first[-1][1]
        # reconnect with Last-Event-ID: only newer events, then live ones arrive on the same open stream
        cut = ids[2]
        with http.stream("GET", f"/api/runs/{rid}/events", headers={"Last-Event-ID": str(cut)}) as r:
            lines = r.iter_lines()
            replay = read_events(lines, until=lambda e: e["kind"] == "ask")
            assert [i for i, _ in replay] == ids[cut:]
            http.post(f"/api/runs/{rid}/answer", json={"ask_id": gate["data"]["ask_id"], "decision": "approve"})
            tail = read_events(lines, until=lambda e: e["kind"] == "run_status" and e["data"]["status"] == "done")
        assert tail[0][0] == ids[-1] + 1 and tail[-1][1]["data"]["status"] == "done"
        # ?after= works too
        with http.stream("GET", f"/api/runs/{rid}/events", params={"after": str(ids[-1])}) as r:
            assert read_events(r.iter_lines(), limit=1)[0][0] == ids[-1] + 1
        # clients that went away did not leak bus subscriptions
        bus = live.svc.runner.bus
        for _ in range(250):
            if not bus._subs.get(rid):
                break
            time.sleep(0.02)
        assert not bus._subs.get(rid)


def test_stream_unknown_run_is_404(home, fake):
    with Live(_services(home, fake)) as live:
        assert live.http.get("/api/runs/42/events").status_code == 404


def test_start_with_unwired_agent_is_400(api, project):
    key = open_project(api, project)["key"]
    (project / PIPE).write_text(yaml.safe_dump({"name": "x", "steps": [
        {"id": "r", "name": "R", "type": "agent", "agent": "codex", "prompt": "review"}]}), encoding="utf-8")
    r = api.post(f"/api/projects/{key}/runs", json={"pipeline_file": PIPE, "title": "t"})
    assert r.status_code == 400 and r.json()["error"] == "codex is not set up yet"


def test_send_back_on_gate_without_target_is_400(api, project):
    (project / PIPE).write_text(yaml.safe_dump({"name": "x", "steps": [
        STEPS[0], {"id": "g", "name": "G", "type": "gate"}]}), encoding="utf-8")
    rid = start(api, project)["run_id"]
    _, gate = wait_gate(api, rid)
    r = api.post(f"/api/runs/{rid}/answer", json={"ask_id": gate["ask_id"], "decision": "send_back"})
    assert r.status_code == 400 and "nowhere to send" in r.json()["error"]


def test_snapshot_route_runs_on_the_event_loop(api):
    import inspect
    [route] = [r for r in api.app.routes if getattr(r, "path", "") == "/api/runs/{run_id}" and "GET" in r.methods]
    assert inspect.iscoroutinefunction(route.endpoint)


def test_app_runs_retention_at_startup(home, fake):
    svc = _services(home, fake)
    svc.store.append_transcript(1, "a", {"x": 1})
    f = svc.store._tfile(1, "a")
    old = time.time() - 40 * 86400
    os.utime(f, (old, old))
    with TestClient(create_app(4567, svc), base_url="http://127.0.0.1:4567"):
        deadline = time.time() + 2
        while f.exists() and time.time() < deadline:
            time.sleep(0.05)
    assert not f.exists()


# ---- history and home ----


def approve(api, rid):
    _, gate = wait_gate(api, rid)
    assert api.post(f"/api/runs/{rid}/answer", json={"ask_id": gate["ask_id"], "decision": "approve"}).status_code == 200
    for _ in range(500):
        if api.get(f"/api/runs/{rid}").json()["run"]["status"] == "done":
            return
        time.sleep(0.02)
    raise AssertionError("not done")


def test_project_runs_summaries(api, project):
    r1 = start(api, project)["run_id"]
    approve(api, r1)
    r2 = start(api, project)["run_id"]
    wait_gate(api, r2)
    key = open_project(api, project)["key"]
    out = api.get(f"/api/projects/{key}/runs").json()
    assert [r["id"] for r in out["runs"]] == [r2, r1]
    new, old = out["runs"]
    assert (new["mini"], old["mini"]) == ("daww", "dddd")
    assert new["ask"]["kind"] == "gate" and (new["ask"]["no"], new["ask"]["name"]) == ("02", "G")
    assert new["ask"]["tool"] is None and new["running"] == []
    assert old["ask"] is None and old["resume_from"] is None and old["status"] == "done"
    assert {"title", "pipeline_file", "branch", "started_at", "ended_at", "cost_usd"} <= set(new)
    assert out["storage_bytes"] > 0 and out["transcript_days"] == 30


def test_audit_route(api, project):
    r1 = start(api, project)["run_id"]
    approve(api, r1)
    texts = [x["text"] for x in api.get(f"/api/runs/{r1}/audit").json()]
    assert texts[:4] == ["Run started from p.yaml", "01 A finished", "02 G is waiting for you", "Approved 02 G"]
    assert api.get("/api/runs/999/audit").status_code == 404


def test_home_prefers_waiting_run_and_counts_line_once(api, git_repo):
    (git_repo / ".claude/pipelines").mkdir(parents=True)
    (git_repo / PIPE).write_text(yaml.safe_dump({"name": "Jira to MR", "default": True, "steps": STEPS}), encoding="utf-8")
    key = open_project(api, git_repo)["key"]
    runs = []
    for b in ("b1", "b2"):
        r = api.post(f"/api/projects/{key}/runs", json={"pipeline_file": PIPE, "title": b, "branch": b})
        assert r.status_code == 200, r.text
        runs.append(r.json()["run_id"])
    r1, r2 = runs
    wait_gate(api, r1)
    approve(api, r2)
    home = api.get("/api/home").json()
    [line] = home["lines"]
    assert (line["key"], line["name"], line["git"], line["line_index"]) == (key, "my repo", True, 0)
    assert line["pipelines"] == [{"file": PIPE, "name": "Jira to MR", "default": True, "agent": "claude-code",
                                  "agents": ["claude-code"]}]
    assert line["run"]["id"] == r1 and line["run"]["ask"]["kind"] == "gate" and line["run"]["branch"] == "b1"


def test_home_recent_has_opened_line_for_non_git_folder(api, project):
    r1 = start(api, project)["run_id"]
    approve(api, r1)
    home = api.get("/api/home").json()
    [line] = home["lines"]
    assert line["git"] is False and line["run"]["id"] == r1
    assert len(home["recent"]) <= 8
    stamps = [x["ts"] for x in home["recent"]]
    assert stamps == sorted(stamps, reverse=True)
    opened = [x for x in home["recent"] if x["text"].startswith("Opened")]
    assert [(x["cls"], x["who"], x["text"], x["project"]) for x in opened] == [
        ("sys", "Workbench", "Opened my project (no git repository, which is fine)", "my project")]
    assert any(x["text"] == "Approved 02 G" and x["project"] == "my project" for x in home["recent"])


def test_home_with_no_runs(api, project):
    open_project(api, project)
    [line] = api.get("/api/home").json()["lines"]
    assert line["run"] is None


def test_settings_get_put(api):
    assert api.get("/api/settings").json() == {"transcript_days": 30}
    assert api.put("/api/settings", json={"transcript_days": 7}).json() == {"transcript_days": 7}
    assert api.get("/api/settings").json() == {"transcript_days": 7}
    for bad in (0, 3651, "x", 7.5, True, None):
        assert api.put("/api/settings", json={"transcript_days": bad}).status_code == 422, bad
    assert api.put("/api/settings", json={}).status_code == 422


def test_resume_from_and_again_routes(api, project):
    rid = start(api, project)["run_id"]
    approve(api, rid)
    r = api.post(f"/api/runs/{rid}/resume-from")
    assert r.status_code == 409 and r.json()["error"] == "Only a failed run can be resumed."
    again = api.post(f"/api/runs/{rid}/again")
    assert again.status_code == 200 and again.json()["run_id"] != rid and "queue_position" in again.json()
    live = start(api, project)["run_id"]
    assert api.post(f"/api/runs/{live}/again").status_code == 409
    assert api.post("/api/runs/999/again").status_code == 404
    assert api.post("/api/runs/999/resume-from").status_code == 404


def test_again_and_resume_with_a_broken_pipeline_are_409(api, project):
    rid = start(api, project)["run_id"]
    approve(api, rid)
    (project / PIPE).write_text("steps: [", encoding="utf-8")
    assert api.post(f"/api/runs/{rid}/again").status_code == 409
    (project / PIPE).unlink()
    assert api.post(f"/api/runs/{rid}/again").status_code == 409


@pytest.mark.parametrize("err", [PipelineError(Path("p.yaml"), "bad step", 2), RuntimeError("git failed"), FileNotFoundError("gone")])
def test_resume_from_open_failure_is_409(api, project, monkeypatch, err):
    rid = start(api, project)["run_id"]
    approve(api, rid)

    async def boom(self, run_id):
        raise err

    monkeypatch.setattr(Runner, "resume_from", boom)
    r = api.post(f"/api/runs/{rid}/resume-from")
    assert r.status_code == 409 and r.json()["error"]


def test_global_stream_carries_every_run(home, fake, tmp_path):
    projects = []
    for n in ("one", "two"):
        p = (tmp_path / n).resolve()
        (p / ".claude/pipelines").mkdir(parents=True)
        (p / PIPE).write_text(yaml.safe_dump({"name": n, "steps": STEPS[:1]}), encoding="utf-8")
        projects.append(p)
    with Live(_services(home, fake)) as live:
        http = live.http
        with http.stream("GET", "/api/events", params={"t": TOKEN}, headers={"X-Workbench-Token": ""}) as r:
            assert r.headers["content-type"].startswith("text/event-stream")
            lines = r.iter_lines()
            rids = []
            for p in projects:
                key = http.post("/api/projects", json={"path": str(p)}).json()["key"]
                rids.append(http.post(f"/api/projects/{key}/runs", json={"pipeline_file": PIPE, "title": "t"}).json()["run_id"])
            done = set()

            def both_done(e):
                if e["kind"] == "run_status" and e["data"]["status"] == "done":
                    done.add(e["run_id"])
                return len(done) == 2

            got = [e for _, e in read_events(lines, until=both_done, limit=200)]
        assert {e["run_id"] for e in got if e["kind"] == "run_status"} == set(rids)
        assert {e["kind"] for e in got} <= {"ask", "answer", "run_status", "step_status", "run_started", "resumed"}
        assert all(isinstance(e["run_id"], int) for e in got)
        bus = live.svc.runner.bus
        for _ in range(250):
            if not bus._subs.get(None):
                break
            time.sleep(0.02)
        assert not bus._subs.get(None)


def test_open_accepts_quoted_and_padded_path(api, tmp_path):
    (tmp_path / "q").mkdir()
    r = api.post("/api/projects", json={"path": f'  "{tmp_path / "q"}"  '})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "q"


def test_pick_folder_returns_chosen_path(api, tmp_path, monkeypatch):
    import workbench.api as mod
    monkeypatch.setattr(mod, "pick_folder", lambda: str(tmp_path))
    assert api.post("/api/pick-folder").json() == {"path": str(tmp_path)}


def test_pick_folder_cancelled_returns_null(api, monkeypatch):
    import workbench.api as mod
    monkeypatch.setattr(mod, "pick_folder", lambda: None)
    assert api.post("/api/pick-folder").json() == {"path": None}


def test_pick_folder_without_dialog_says_to_type(api, monkeypatch):
    import workbench.api as mod

    def nope():
        raise RuntimeError("no display")
    monkeypatch.setattr(mod, "pick_folder", nope)
    r = api.post("/api/pick-folder")
    assert r.status_code == 501 and "paste" in r.json()["error"]


def test_pipelines_list_and_file_carry_inputs(api, project):
    fx = Path(__file__).parent / "fixtures" / "run-inputs.editor.yaml"
    (project / ".claude/pipelines/ri.yaml").write_text(fx.read_text(encoding="utf-8"), encoding="utf-8")
    key = open_project(api, project)["key"]
    lst = api.get(f"/api/projects/{key}/pipelines").json()["pipelines"]
    ri = next(p for p in lst if p["name"] == "Run inputs")
    assert ri["inputs"][0]["id"] == "jira"
    r = api.get(f"/api/projects/{key}/pipelines/file", params={"path": ".claude/pipelines/ri.yaml"}).json()
    assert r["pipeline"]["inputs"][0]["id"] == "jira"
    step = next(s for s in r["pipeline"]["steps"] if s["id"] == "review-depth")
    assert step["fields"][0]["options"][1] == {"label": "Low", "description": "Fast, fewer findings"}


def test_pick_files_returns_paths_and_trusts_them(api, project, tmp_path, monkeypatch):
    from workbench import api as api_mod
    f = tmp_path / "spec.pdf"
    f.write_bytes(b"pdf")
    pf = project / PIPE
    d = yaml.safe_load(pf.read_text(encoding="utf-8"))
    d["inputs"] = [{"id": "docs", "label": "Docs", "kind": "files"}]
    pf.write_text(yaml.safe_dump(d), encoding="utf-8")
    monkeypatch.setattr(api_mod, "pick_files", lambda: [str(f)])
    r = api.post("/api/pick-files")
    assert r.json() == {"paths": [str(f)]}
    start(api, project, inputs={"docs": [str(f)]})


def test_pick_files_without_dialog_is_501(api, monkeypatch):
    from workbench import api as api_mod

    def none():
        raise RuntimeError("no display")
    monkeypatch.setattr(api_mod, "pick_files", none)
    r = api.post("/api/pick-files")
    assert r.status_code == 501 and r.json()["error"] == "No file dialog on this machine."


def test_start_with_bad_input_is_422_with_field(api, project):
    pf = project / PIPE
    d = yaml.safe_load(pf.read_text(encoding="utf-8"))
    d["inputs"] = [{"id": "jira", "label": "Jira", "kind": "text", "required": True}]
    pf.write_text(yaml.safe_dump(d), encoding="utf-8")
    key = open_project(api, project)["key"]
    r = api.post(f"/api/projects/{key}/runs", json={"pipeline_file": PIPE, "title": "t", "inputs": {}})
    assert r.status_code == 422 and r.json()["field"] == "jira" and "required" in r.json()["error"]


def test_answer_input_with_bad_values_is_422(api, project):
    (project / PIPE).write_text(yaml.safe_dump({"name": "x", "steps": [
        {"id": "i", "name": "I", "type": "input",
         "fields": [{"id": "depth", "label": "Depth", "kind": "text", "required": True}]}]}), encoding="utf-8")
    rid = start(api, project)["run_id"]
    for _ in range(500):
        ask = next((a for a in api.get(f"/api/runs/{rid}").json()["pending"] if a["kind"] == "input"), None)
        if ask:
            break
        time.sleep(0.02)
    r = api.post(f"/api/runs/{rid}/answer", json={"ask_id": ask["ask_id"], "decision": "submit", "values": {}})
    assert r.status_code == 422 and r.json()["field"] == "depth" and "required" in r.json()["error"]
    r = api.post(f"/api/runs/{rid}/answer",
                 json={"ask_id": ask["ask_id"], "decision": "submit", "values": {"depth": "Low"}})
    assert r.status_code == 200


def test_run_budget_comes_from_the_project_unless_the_start_form_sets_one(api, project):
    key = open_project(api, project)["key"]
    assert api.get(f"/api/projects/{key}/settings").json()["budget_usd"] == 5.0
    assert api.put(f"/api/projects/{key}/budget", json={"budget_usd": 0}).status_code == 422
    assert api.put(f"/api/projects/{key}/budget", json={"budget_usd": 12.5}).json() == {"budget_usd": 12.5}
    first = start(api, project)["run_id"]
    assert api.get(f"/api/runs/{first}").json()["run"]["budget_usd"] == 12.5
    wait_gate(api, first)
    api.post(f"/api/runs/{first}/stop")
    second = start(api, project, budget_usd=2)["run_id"]
    assert api.get(f"/api/runs/{second}").json()["run"]["budget_usd"] == 2


def test_rerun_route(api, project):
    rid = start(api, project)["run_id"]
    approve(api, rid)
    r = api.post(f"/api/runs/{rid}/rerun", json={"from_step": "x"})
    assert r.status_code == 200 and r.json()["run_id"] != rid and "queue_position" in r.json()
    new = api.get(f"/api/runs/{r.json()['run_id']}").json()
    assert (new["run"]["from_run"], new["run"]["from_step"]) == (rid, "x")
    bad = api.post(f"/api/runs/{rid}/rerun", json={"from_step": "zz"})
    assert bad.status_code == 409 and bad.json()["error"] == "Step zz is not in the pipeline any more."
    assert api.post("/api/runs/999/rerun", json={"from_step": "x"}).status_code == 404


def test_prompt_file_route(api, project):
    key = open_project(api, project)["key"]
    (project / ".claude/pipelines/prompts").mkdir()
    (project / ".claude/pipelines/prompts/r.md").write_text("hello", encoding="utf-8")
    (project.parent / "secret.md").write_text("no", encoding="utf-8")
    q = {"pipeline": PIPE}
    r = api.get(f"/api/projects/{key}/pipelines/prompt-file", params={**q, "path": "prompts/r.md"})
    assert r.status_code == 200 and r.json() == {"text": "hello"}
    assert api.get(f"/api/projects/{key}/pipelines/prompt-file", params={**q, "path": "../../../secret.md"}).status_code == 400
    assert api.get(f"/api/projects/{key}/pipelines/prompt-file", params={**q, "path": "nope.md"}).status_code == 404


def test_placement_and_start_on_a_new_branch(api, fake, git_repo):
    (git_repo / ".claude/pipelines").mkdir(parents=True)
    (git_repo / PIPE).write_text(yaml.safe_dump({"name": "P", "steps": STEPS}), encoding="utf-8")
    fake.script["placement"] = [StepResult(True, "s", 0.001, 1, '{"mode":"branch","branch":"fix/x","reason":"small"}')]
    key = api.post("/api/projects", json={"path": str(git_repo)}).json()["key"]
    got = api.post(f"/api/projects/{key}/placement", json={"query": "small fix", "agent": "claude-code"}).json()
    assert (got["mode"], got["branch"], got["current"]) == ("branch", "fix/x", "main") and got["dirty"]
    body = {"pipeline_file": PIPE, "title": "t", "branch": "fix/x", "switch": "ask"}
    refused = api.post(f"/api/projects/{key}/runs", json=body)
    assert refused.status_code == 400 and "uncommitted" in refused.json()["error"]
    assert api.post(f"/api/projects/{key}/runs", json=body | {"switch": "bring"}).status_code == 200
    bad = api.post(f"/api/projects/{key}/placement", json={"query": "x", "agent": "codex"})
    assert bad.status_code == 400


def test_commands_list_skills_for_a_known_project_only(api, project):
    key = open_project(api, project)["key"]
    sk = project / ".codex/skills/release-notes"
    sk.mkdir(parents=True)
    (sk / "SKILL.md").write_text("---\nname: release-notes\ndescription: Write the release notes\n---\nbody", encoding="utf-8")
    got = api.get("/api/commands", params={"project": key, "agent": "codex"}).json()
    assert {"name": "release-notes", "description": "Write the release notes", "hint": "",
            "insert": "$release-notes "} in got["commands"]
    by_path = api.get("/api/commands", params={"project": str(project), "agent": "github-copilot"}).json()
    assert by_path["commands"] == [] or all(c["insert"].startswith("Use the ") for c in by_path["commands"])
    assert api.get("/api/commands", params={"project": "/etc", "agent": "codex"}).status_code == 404
    assert api.get("/api/commands", params={"project": key, "agent": "claude-code"}).json() == {"commands": [], "error": ""}


def test_mac_dialog_cancel_and_paths(monkeypatch):
    import subprocess
    from workbench import api as mod
    got = iter([subprocess.CompletedProcess([], 1, "", "execution error: User canceled. (-128)"),
                subprocess.CompletedProcess([], 0, "/a/b\n/c d/e\n", "")])
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: next(got))
    assert mod._mac_choose("x") == []
    assert mod._mac_choose("x") == ["/a/b", "/c d/e"]
