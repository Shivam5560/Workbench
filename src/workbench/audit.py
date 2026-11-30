"""The audit timeline of a run: its events as plain sentences."""
from __future__ import annotations

from pathlib import PurePosixPath

from .pipeline import AGENT_LABELS
from .store import Event

_NOTE_ANSWERS = ("approve", "send_back")


def audit_lines(events: list[Event], steps: list[dict]) -> list[dict]:
    """`steps` are snapshot()["steps"]; names come from the pipeline as it is now."""
    by_id = {s["id"]: s for s in steps}
    asks: dict[str, dict] = {}  # ask_id -> {kind, payload}
    out: list[dict] = []
    status = last_failed = None

    def S(sid):
        s = by_id.get(sid)
        return f"{s['no']} {s['name']}" if s else str(sid)

    def agent(sid):
        return AGENT_LABELS.get((by_id.get(sid) or {}).get("agent"), "Agent")

    def add(e, cls, who, text, note=None):
        out.append({"ts": e.ts, "cls": cls, "who": who, "text": text, "note": note})

    def sys(e, text):
        add(e, "sys", "Workbench", text)

    for e in events:
        d, k = e.data, e.kind
        if k == "run_started":
            sys(e, f"Run started from {PurePosixPath(d['pipeline_file']).name}")
        elif k == "resumed":
            add(e, "you", "You", f"Resumed the run from {S(e.step_id)}")
        elif k == "step_status":
            st, typ = d["status"], (by_id.get(e.step_id) or {}).get("type")
            if st == "failed":
                last_failed = e.step_id
                add(e, "bad", "Workbench", f"{S(e.step_id)} failed")
            elif st == "done" and typ in ("agent", "action"):
                add(e, "agent", agent(e.step_id), f"{S(e.step_id)} finished")
            elif st == "done" and typ == "check":
                sys(e, f"{S(e.step_id)} passed")
        elif k == "ask":
            asks[d["ask_id"]] = {"kind": d["kind"], "payload": d["payload"]}
            p = d["payload"]
            if d["kind"] == "gate":
                sys(e, f"{S(e.step_id)} is waiting for you")
            elif d["kind"] == "permission":
                cmd = p["input"].get("command") if p["tool"] == "Bash" else None
                sys(e, f"{S(e.step_id)} asked to run {cmd}" if cmd else f"{S(e.step_id)} asked to use {p['tool']}")
            elif d["kind"] == "folder":
                sys(e, f"{S(e.step_id)} asked to {'change files in' if p['write'] else 'read'} {p['path']}")
            elif d["kind"] == "budget":
                sys(e, f"The run has used its ${p['budget_usd']:.2f} budget")
            elif d["kind"] == "input":
                sys(e, f"{S(e.step_id)} is waiting for your input")
            elif d["kind"] == "question":
                sys(e, f"{S(e.step_id)} asked you a question")
        elif k == "answer" and e.actor == "you":
            ask = asks.get(d["ask_id"])
            if ask:
                _answer(e, ask, d, S(e.step_id), S((by_id.get(e.step_id) or {}).get("on_send_back")), add)
        elif k == "message":
            held = " · held until you answered" if d.get("held") else ""
            add(e, "you", "You", f"{d['text']} ({S(e.step_id)}{held})")
        elif k == "undelivered":
            add(e, "bad", "Workbench", d["message"])
        elif k == "reply":
            add(e, "agent", agent(e.step_id), d["text"][:200])
        elif k == "error":
            add(e, "bad", "Workbench", d["message"])
        elif k == "run_status":
            st = d["status"]
            if st == "paused":
                sys(e, "Run paused")
            elif st in ("running", "waiting") and status == "paused":
                sys(e, "Run resumed")
            elif st in ("done", "stopped"):
                sys(e, "Run finished" if st == "done" else "Run stopped")
            elif st == "failed":
                add(e, "bad", "Workbench", f"Run failed at {S(last_failed)}" if last_failed else "Run failed")
            status = st
    return out


def _answer(e, ask, d, s, back, add) -> None:
    kind, dec, p = ask["kind"], d["decision"], ask["payload"]
    note = d.get("note") if dec in _NOTE_ANSWERS else None
    if kind == "gate":
        if dec == "approve":
            text = f"Approved {s}"
        else:
            return add(e, "you", "You", f"Sent {s} back to {back}", note)
    elif kind == "permission":
        cmd = p["input"].get("command") if p["tool"] == "Bash" else None
        text = {"allow_once": f"Allowed once: {cmd or p['tool']} ({s})",
                "always": f"Allowed {(cmd or p['tool']).split()[0]} for this project ({s})",
                "deny": f"Didn't allow {(cmd or p['tool']).split()[0]} ({s})"}[dec]
    elif kind == "folder":
        level = "read and write" if p["write"] else "read only"
        text = {"allow_once": f"Allowed once: {p['path']} ({s})", "always": f"Always allow {p['path']}, {level} ({s})",
                "deny": f"Didn't allow {p['path']} ({s})"}[dec]
    elif kind == "check_failed":
        text = f"Retried {s}" if dec == "retry" else f"Stopped the run at {s}"
    elif kind == "input":
        text = f"Filled in {s}"
    elif kind == "question":
        answers = "; ".join(f"{q}: {a}" for q, a in (d.get("values") or {}).items())
        text = f"Answered {s}: {answers}" if dec == "answer" else f"Skipped the question ({s})"
    else:
        text = "Allowed $5.00 more" if dec == "raise" else "Stopped the run at its budget"
    add(e, "you", "You", text, note)
