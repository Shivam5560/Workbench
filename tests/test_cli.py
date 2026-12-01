import re
import socket

import pytest

from workbench import cli

def test_server_config_keeps_the_proactor_loop_on_windows():
    import asyncio
    import sys

    from workbench.cli import server_config

    cfg = server_config(None, 1)
    assert (cfg.host, cfg.loop, cfg.reload) == ("127.0.0.1", "asyncio", False)
    loop = cfg.get_loop_factory()()
    try:
        if sys.platform == "win32":  # subprocess support for check steps and the Agent SDK
            assert isinstance(loop, asyncio.ProactorEventLoop)
    finally:
        loop.close()


def test_real_services_wire_all_three_agents(tmp_path):
    from workbench.cli import build_services
    s = build_services(tmp_path, demo=False)
    assert sorted(s.runner.providers) == ["claude-code", "codex", "github-copilot"]


@pytest.fixture
def launch(tmp_path, monkeypatch):
    """Runs cli.main without serving or opening a browser."""
    monkeypatch.setenv("WORKBENCH_HOME", str(tmp_path / "home"))
    monkeypatch.setattr("uvicorn.Server.run", lambda self: None)
    monkeypatch.setattr(cli, "_port_free", lambda port: True)
    return cli.main


def test_launch_url_is_port_9999_and_carries_only_the_token(tmp_path, launch, capsys):
    from workbench.store import Store
    d = tmp_path / "My Projects" / "a&b#c%d"
    d.mkdir(parents=True)
    launch([str(d), "--no-browser"])
    out = capsys.readouterr().out.strip()
    assert re.fullmatch(r"http://127\.0\.0\.1:9999/\?t=[\w-]+", out)
    assert [p["path"] for p in Store(tmp_path / "home").projects()] == [str(d.resolve())]


def test_missing_folder_is_refused(tmp_path, launch, capsys):
    with pytest.raises(SystemExit):
        launch([str(tmp_path / "nope"), "--no-browser"])
    assert "folder not found" in capsys.readouterr().err


def test_busy_port_exits_before_touching_runs(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("WORKBENCH_HOME", str(tmp_path / "home"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        with pytest.raises(SystemExit) as e:
            cli.main(["--port", str(s.getsockname()[1]), "--no-browser"])
    assert e.value.code == 1 and "in use" in capsys.readouterr().err
    assert not (tmp_path / "home" / "workbench.sqlite").exists()


# ---- server.json and `workbench run` ----

import json  # noqa: E402
import os  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

import uvicorn  # noqa: E402
import yaml  # noqa: E402

from workbench import cli_run  # noqa: E402
from workbench.pipeline import Pipeline  # noqa: E402


def test_server_file_written_0600_and_removed(tmp_path, launch, monkeypatch):
    seen = {}

    def run(self):
        f = tmp_path / "home" / "server.json"
        seen["data"], seen["mode"] = json.loads(f.read_text()), f.stat().st_mode & 0o777

    monkeypatch.setattr("uvicorn.Server.run", run)
    cli.main(["--no-browser", "--port", "4999"])
    d = seen["data"]
    assert d["url"] == "http://127.0.0.1:4999" and d["pid"] == os.getpid() and d["token"] and d["cli_token"]
    assert d["token"] != d["cli_token"]
    if os.name != "nt":
        assert seen["mode"] == 0o600
    assert not (tmp_path / "home" / "server.json").exists()


def test_stale_server_file_means_not_running(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("WORKBENCH_HOME", str(tmp_path))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]  # nothing listens here once closed
    (tmp_path / "server.json").write_text(json.dumps({"url": f"http://127.0.0.1:{port}", "token": "t",
                                                      "cli_token": "c", "pid": 1}))
    assert cli_run.main(["p", str(tmp_path)]) == 2
    assert "Workbench isn't running. Start it with: workbench" in capsys.readouterr().err


def test_no_server_file_means_not_running(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("WORKBENCH_HOME", str(tmp_path))
    assert cli_run.main(["p", str(tmp_path)]) == 2
    assert "Workbench isn't running" in capsys.readouterr().err


def test_parse_inputs_kinds(tmp_path):
    p = Pipeline.model_validate({"name": "P", "inputs": [
        {"id": "t", "label": "T", "kind": "text"}, {"id": "m", "label": "M", "kind": "multichoice", "options": ["x", "y"]},
        {"id": "ok", "label": "OK", "kind": "yesno"}, {"id": "f", "label": "F", "kind": "files"}],
        "steps": [{"id": "a", "name": "A", "type": "agent", "prompt": "p"}]})
    got = cli_run.parse_inputs(p, ["t=hi=there", "m=x", "m=y", "ok=yes", "f=a.txt"], tmp_path)
    assert got == {"t": "hi=there", "m": ["x", "y"], "ok": True, "f": [str((tmp_path / "a.txt").resolve())]}
    with pytest.raises(ValueError, match="No input called zz in P."):
        cli_run.parse_inputs(p, ["zz=1"], tmp_path)
    with pytest.raises(ValueError, match="ok takes yes or no"):
        cli_run.parse_inputs(p, ["ok=maybe"], tmp_path)


@pytest.fixture
def live(tmp_path, monkeypatch):
    """A real server on a free port, with the fake provider, and its server.json."""
    from workbench.api import Services, create_app
    from workbench.bus import EventBus
    from workbench.engine.runner import Runner
    from workbench.providers.fake import FakeProvider
    from workbench.slots import SlotLocks
    from workbench.store import Store

    home = tmp_path / "home"
    monkeypatch.setenv("WORKBENCH_HOME", str(home))
    monkeypatch.setattr(cli_run, "POLL_S", 0.05)
    store = Store(home)
    svc = Services(store, Runner(store, {"claude-code": FakeProvider({})}, SlotLocks(), EventBus(), home / "c.sqlite"))
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(cli.server_config(create_app("tok", port, svc, cli_token="cli"), port))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    while not server.started:
        time.sleep(0.01)
    (home / "server.json").write_text(json.dumps({"url": f"http://127.0.0.1:{port}", "token": "tok",
                                                  "cli_token": "cli", "pid": os.getpid()}))
    project = tmp_path / "proj"
    (project / ".claude/pipelines").mkdir(parents=True)
    yield project, svc
    server.should_exit = True
    t.join(5)


def write(project, steps, inputs=()):
    (project / ".claude/pipelines/p.yaml").write_text(
        yaml.safe_dump({"name": "P", "inputs": list(inputs), "steps": steps}), encoding="utf-8")


def test_run_starts_and_waits(live, capsys):
    project, svc = live
    write(project, [{"id": "a", "name": "A", "type": "agent", "prompt": "p"}])
    assert cli_run.main(["p", str(project), "--wait"]) == 0
    out = capsys.readouterr().out
    assert "Run 1 started: http://127.0.0.1:" in out and "/?t=tok" in out and "01 A: done" in out


def test_run_failed_exits_1_and_bad_pipeline_exits_2(live, capsys):
    project, svc = live
    write(project, [{"id": "c", "name": "C", "type": "check", "run": "exit 3"}])
    rc = {}
    t = threading.Thread(target=lambda: rc.setdefault("v", cli_run.main(["p.yaml", str(project), "--wait"])))
    t.start()
    for _ in range(500):  # the failed check asks retry or stop
        if "Needs you" in capsys.readouterr().out:
            break
        time.sleep(0.02)
    srv = json.loads(cli_run.server_file().read_text())
    ask = cli_run._call(srv, "GET", "/api/runs/1")["pending"][0]
    cli_run._call(srv, "POST", "/api/runs/1/answer", {"ask_id": ask["ask_id"], "decision": "stop"})
    t.join(10)
    assert rc["v"] == 1
    assert cli_run.main(["nope", str(project)]) == 2
    assert "No pipeline called nope" in capsys.readouterr().err


def test_files_from_cli_needs_cli_token(live, tmp_path):
    import urllib.request
    project, svc = live
    write(project, [{"id": "a", "name": "A", "type": "agent", "prompt": "p"}],
          [{"id": "f", "label": "F", "kind": "files"}])
    secret = tmp_path / "s.txt"
    secret.write_text("x")
    url = json.loads((tmp_path / "home" / "server.json").read_text())["url"]

    def start(tok):
        key = json.load(urllib.request.urlopen(urllib.request.Request(
            url + "/api/projects", json.dumps({"path": str(project)}).encode(),
            {"x-workbench-token": tok, "content-type": "application/json"})))["key"]
        req = urllib.request.Request(url + f"/api/projects/{key}/runs", json.dumps(
            {"pipeline_file": ".claude/pipelines/p.yaml", "title": "t", "inputs": {"f": [str(secret)]},
             "files_from_cli": True}).encode(), {"x-workbench-token": tok, "content-type": "application/json"})
        try:
            return urllib.request.urlopen(req).status
        except urllib.error.HTTPError as e:
            return e.code

    assert start("tok") == 422  # the browser's token can't vouch for files
    assert start("cli") == 200
