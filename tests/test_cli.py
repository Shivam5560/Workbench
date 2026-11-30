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
