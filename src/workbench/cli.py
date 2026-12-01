import argparse
import json
import os
import socket
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn

from . import cli_run
from .api import Services, create_app
from .bus import EventBus
from .engine.runner import Runner
from .paths import app_home
from .providers.claude import ClaudeCodeProvider
from .providers.codex import CodexProvider
from .providers.copilot import CopilotProvider
from .providers.demo import DEMO_SCRIPT
from .providers.fake import FakeProvider
from .security import new_token
from .slots import SlotLocks
from .store import Store

DEMO_DELAY = 0.6  # seconds between scripted events, so the UI looks live
DEFAULT_PORT = 9999


def _port_free(port: int) -> bool:
    with socket.socket() as s:
        if os.name != "nt":  # as uvicorn binds; on Windows this option would let us bind a port in use
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def build_services(home: Path, demo: bool) -> Services:
    """Real Claude Code provider, or with demo=True one scripted provider for every agent name."""
    if demo:
        fake = FakeProvider(DEMO_SCRIPT, delay=DEMO_DELAY)
        providers = {"claude-code": fake, "codex": fake, "github-copilot": fake}
    else:
        providers = {"claude-code": ClaudeCodeProvider(), "codex": CodexProvider(), "github-copilot": CopilotProvider()}
    store = Store(home)
    return Services(store, Runner(store, providers, SlotLocks(), EventBus(), home / "checkpoints.sqlite"))


def server_config(app, port: int) -> uvicorn.Config:
    # loop="asyncio" is the Proactor loop on Windows; check steps and the Agent SDK spawn subprocesses and
    # need it. Never "uvloop"/selector, never reload (its subprocess mode switches to the selector loop).
    return uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", loop="asyncio")


def _write_server_file(port: int, token: str, cli_token: str) -> Path:
    """Where `workbench run` finds this server. Only this user may read it: it holds both tokens."""
    f = app_home() / cli_run.SERVER_FILE
    f.unlink(missing_ok=True)  # a stale one from a crash may belong to another mode
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"url": f"http://127.0.0.1:{port}", "token": token, "cli_token": cli_token, "pid": os.getpid()}, fh)
    return f


def _remove_server_file(f: Path) -> None:
    try:
        if json.loads(f.read_text(encoding="utf-8")).get("pid") == os.getpid():  # never another server's
            f.unlink()
    except (OSError, ValueError):
        pass


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["run"]:
        sys.exit(cli_run.main(argv[1:]))
    p = argparse.ArgumentParser(prog="workbench", epilog="Start a run from the terminal: workbench run --help")
    p.add_argument("path", nargs="?", help="project folder to open (leave out to start on home)")
    p.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"default {DEFAULT_PORT}")
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args(argv)
    folder = None if a.path is None else Path(a.path).expanduser()
    if folder and not folder.is_dir():
        p.error(f"folder not found: {a.path}")
    # Checked before anything else: a second Workbench would "recover" the first one's live runs before failing to bind.
    if not _port_free(a.port):
        p.exit(1, f"workbench: port {a.port} is in use. Is Workbench already running? Close it, or pass --port N.\n")
    services = build_services(app_home(), os.environ.get("WORKBENCH_FAKE") == "1")
    if folder:
        services.store.add_project(folder)  # most recently opened, so the page selects it
    token, cli_token = new_token(), new_token()
    url = f"http://127.0.0.1:{a.port}/?t={token}"
    print(url, flush=True)
    if not a.no_browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    f = _write_server_file(a.port, token, cli_token)
    try:
        uvicorn.Server(server_config(create_app(token, a.port, services, cli_token=cli_token), a.port)).run()
    finally:
        _remove_server_file(f)
