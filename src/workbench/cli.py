import argparse
import os
import socket
import threading
import urllib.parse
import webbrowser
from pathlib import Path

import uvicorn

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


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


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


def _launch_url(port: int, token: str, path: str | Path | None) -> str:
    """Without a folder the page opens on home, where Open shows the folder dialog."""
    params = {"t": token} if path is None else {"t": token, "open": str(Path(path).resolve())}
    q = urllib.parse.urlencode(params)
    return f"http://127.0.0.1:{port}/?{q}"


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="workbench")
    p.add_argument("path", nargs="?", help="project folder to open (leave out to start on home)")
    p.add_argument("--port", type=int)
    p.add_argument("--no-browser", action="store_true")
    a = p.parse_args(argv)
    port = a.port or _free_port()
    token = new_token()
    url = _launch_url(port, token, a.path)
    print(url, flush=True)
    if not a.no_browser:
        threading.Timer(1.0, webbrowser.open, [url]).start()
    services = build_services(app_home(), os.environ.get("WORKBENCH_FAKE") == "1")
    uvicorn.Server(server_config(create_app(token, port, services), port)).run()
