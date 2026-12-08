"""Push alerts: post to Slack, Google Chat or any webhook when a run needs a person, or ends.

Webhooks are this computer's settings, per project (`alerts:<project key>`): a URL is a secret, so it never goes in
the repo. Each webhook names the events it gets. Sending never blocks or fails a run; a failure is only logged."""
from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path

import httpx

from workbench.bus import EventBus
from workbench.paths import project_key
from workbench.pipeline import flat_steps, load_pipeline
from workbench.store import Event, Store

log = logging.getLogger(__name__)
_sending: set[asyncio.Task] = set()

KINDS = ("slack", "gchat", "generic")
# what can alert: the asks (a person's turn), shared requests, and the end of a run
EVENTS = ("question", "permission", "folder", "input", "gate", "check_failed", "budget",
          "review", "handoff", "returned", "done", "failed")
DEFAULT_EVENTS = [e for e in EVENTS if e != "done"]
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,39}$")
_TURN = {"question": "has a question for you", "permission": "asks to use a tool", "folder": "asks to use a linked folder",
         "input": "is waiting for your input", "gate": "is ready for your review", "check_failed": "failed",
         "budget": "has used its budget"}


def _key(project: Path | str) -> str:
    return f"alerts:{project_key(Path(project))}"


def hooks(store: Store, project: Path | str) -> list[dict]:
    return store.get_setting(_key(project), [])


def save_hooks(store: Store, project: Path | str, items: list[dict]) -> list[dict]:
    clean, names = [], set()
    for h in items:
        name, url, kind = str(h.get("name", "")).strip(), str(h.get("url", "")).strip(), h.get("kind")
        if not NAME.match(name):
            raise ValueError("A webhook's name is letters, digits, space, dot, dash or underscore, up to 40.")
        if name in names:
            raise ValueError(f"Two webhooks are named {name}.")
        if kind not in KINDS:
            raise ValueError(f"A webhook's kind is one of {', '.join(KINDS)}.")
        if not re.match(r"^https?://[^\s]+$", url):
            raise ValueError(f"The URL of {name} must start with https://.")
        events = [e for e in h.get("events") or [] if e in EVENTS]
        names.add(name)
        clean.append({"name": name, "kind": kind, "url": url, "events": events})
    store.set_setting(_key(project), clean)
    return clean


def body(kind: str, text: str, extra: dict) -> dict:
    """Slack and Google Chat both take {"text"}; a generic webhook also gets the fields."""
    return {"text": text} if kind in ("slack", "gchat") else {"text": text, **extra}


async def send(hook: dict, text: str, extra: dict | None = None, timeout: float = 10.0) -> str:
    """'' when sent, else why not."""
    try:
        async with httpx.AsyncClient(timeout=timeout) as c:
            r = await c.post(hook["url"], json=body(hook["kind"], text, extra or {}))
        return "" if r.is_success else f"The webhook answered {r.status_code}."
    except httpx.HTTPError as e:
        return f"Couldn't reach the webhook: {e.__class__.__name__}."


def message(store: Store, e: Event) -> tuple[str, str, dict] | None:
    """(event, text, fields) for an event that alerts, else None."""
    if e.kind == "ask":
        event = e.data.get("kind")
    elif e.kind == "run_status" and e.data.get("status") in ("done", "failed"):
        event = e.data["status"]
    elif e.kind in ("review", "handoff", "returned"):
        event = e.kind
    else:
        return None
    if event not in EVENTS:
        return None
    try:
        row = store.get_run(e.run_id)
    except KeyError:
        return None
    project = Path(row.project_path).name
    step = e.step_id
    try:
        names = {s.id: s.name for s in flat_steps(load_pipeline(Path(row.project_path) / row.pipeline_file))}
        step = names.get(e.step_id, e.step_id)
    except Exception:  # the pipeline changed or broke since: the id will do
        pass
    head = f"{project} · Run {row.id} “{row.title}”"
    if event in _TURN:
        text = f"{head}: {step} {_TURN[event]}."
    elif event == "review":
        text = f"{head}: {e.data.get('from_name') or 'A teammate'} asks {e.data.get('to_name') or e.data.get('to')} to review {step}."
    elif event == "handoff":
        text = f"{head}: {e.data.get('from_name') or 'A teammate'} handed {e.data.get('to_name') or e.data.get('to')} {step}. Open Workbench, For you."
    elif event == "returned":
        text = f"{head}: {e.data.get('to_name') or e.data.get('to')} {e.data.get('words') or 'returned the work'} ({step})."
    else:
        text = f"{head} {'finished' if event == 'done' else 'failed'}."
    return event, text, {"event": event, "project": project, "run": row.id, "title": row.title, "step": step}


def attach(store: Store, bus: EventBus) -> None:
    """Every alerting event goes to the project's webhooks that want it. Sending runs in the background."""
    def on_event(e: Event) -> None:
        m = message(store, e)
        if m is None:
            return
        event, text, extra = m
        for h in hooks(store, store.get_run(e.run_id).project_path):
            if event in h["events"]:
                t = asyncio.get_running_loop().create_task(_send_logged(h, text, extra))
                _sending.add(t)  # referenced so it is not collected
                t.add_done_callback(_sending.discard)
    bus.listeners.append(on_event)


async def _send_logged(h: dict, text: str, extra: dict) -> None:
    why = await send(h, text, extra)
    if why:
        log.warning("webhook %s: %s", h["name"], why)
