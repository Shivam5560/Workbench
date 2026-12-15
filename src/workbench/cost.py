"""`workbench cost [run]`: where a run's tokens went, from the run store. Read-only: it never changes the store."""
from __future__ import annotations

import json
import re
import sqlite3
import sys
from collections import defaultdict

from .paths import app_home

KINDS = ("input", "cached", "write", "output")
IMAGE = re.compile(r"\.(png|jpe?g|gif|webp)$", re.I)  # a tool result's characters are base64, not text
REWRITE = 0.8  # a resumed session whose first call writes this share of its context again: its cache had expired


def k(n: float) -> str:
    return f"{n / 1e6:.2f}M" if n >= 1e6 else f"{n / 1e3:.0f}k"


def main(argv: list[str]) -> int:
    f = app_home() / "workbench.sqlite"
    if not f.is_file():
        print(f"No Workbench run store at {f}. Set WORKBENCH_HOME if yours is elsewhere.", file=sys.stderr)
        return 1
    db = sqlite3.connect(f"{f.resolve().as_uri()}?mode=ro", uri=True)
    if not argv:
        for r in db.execute("SELECT id, title, status, cost_usd, tokens FROM runs ORDER BY id DESC LIMIT 20"):
            print(f"{r[0]:>5}  ${r[3] or 0:>7.2f}  {k(r[4] or 0):>7}  {r[2]:<8} {r[1]}")
        return 0
    if not argv[0].isdigit():
        print("usage: workbench cost [run id]", file=sys.stderr)
        return 2
    run = int(argv[0])
    print(report(db, run))
    return 0


def report(db: sqlite3.Connection, run: int) -> str:
    steps: dict[str, dict] = {}
    sessions: dict[str, list[str]] = defaultdict(list)  # step -> its sessions, in order
    current: dict[str, str] = {}  # step -> the session its tool calls belong to now
    reads: dict[str, set[str]] = defaultdict(set)  # file -> sessions that read it
    deciders, rewrites, seen = 0.0, [], set()
    rows = db.execute("SELECT step_id, kind, data FROM events WHERE run_id=? AND kind IN "
                      "('usage', 'session', 'step_status', 'tool') ORDER BY seq", (run,)).fetchall()
    own = {json.loads(d)["session_id"] for _, kind, d in rows if kind == "session"}
    for step, kind, raw in rows:
        d = json.loads(raw)
        if kind == "session":
            current[step] = d["session_id"]
            if d["session_id"] not in sessions[step]:
                sessions[step].append(d["session_id"])
            continue
        if kind == "tool":
            if d.get("name") == "Read" and d.get("target"):
                reads[d["target"]].add(current.get(step) or step)
            continue
        s = steps.setdefault(step, {**dict.fromkeys(KINDS, 0), "usd": 0.0, "rounds": 0, "calls": 0, "first": 0,
                                    "peak": 0, "models": set(), "big": []})
        if kind == "step_status":  # a round starts at "run", except going on after a question was answered
            s["rounds"] += d.get("status") == "run" and s.get("was") != "ask"
            s["was"] = d.get("status")
            continue
        if d.get("session") and d["session"] not in own:  # a skip decision (`when_ask`), not the step itself
            deciders += d.get("usd") or 0
            continue
        s["usd"] += d.get("usd") or 0
        for m in d.get("models") or []:
            s["models"].add(m.get("model", "?"))
            for x in KINDS:
                s[x] += m.get(x) or 0
        c = d.get("context") or {}
        s["calls"] += c.get("calls", 0)
        s["first"] = s["first"] or c.get("first", 0)
        s["peak"] = max(s["peak"], c.get("peak", 0))
        s["big"] += c.get("largest", [])
        sid, write = d.get("session"), sum(m.get("write") or 0 for m in d.get("models") or [])
        if sid in seen and c.get("first", 0) > 50_000 and write >= REWRITE * c["first"]:
            rate = max(d["models"], key=lambda m: m.get("write") or 0).get("rates", {}).get("write", 0)
            rewrites.append(f"  {step}: resumed session {sid[:8]} at {k(c['first'])} after its cache expired; "
                            f"writing that again cost about ${c['first'] * rate / 1e6:.2f}")
        seen.add(sid)
    steps = {n: s for n, s in steps.items() if s["usd"] or s["calls"]}
    if not steps:
        return f"Run {run} has no recorded usage."
    total = sum(s["usd"] for s in steps.values()) + deciders
    out = [f"{'step':<20}{'cost':>8}{'share':>7}{'rounds':>7}{'calls':>6}{'first':>7}{'peak':>7}{'new':>8}"
           f"{'write':>8}{'cached':>8}{'output':>8}  sessions  models"]
    for name, s in steps.items():
        ids = sessions.get(name) or ["-"]
        out.append(f"{name[:19]:<20}{s['usd']:>8.2f}{s['usd'] / total if total else 0:>7.0%}{s['rounds']:>7}{s['calls']:>6}"
                   f"{k(s['first']):>7}{k(s['peak']):>7}{k(s['input'] + s['write']):>8}{k(s['write']):>8}"
                   f"{k(s['cached']):>8}{k(s['output']):>8}  {', '.join(i[:8] for i in ids):<9} "
                   f"{', '.join(sorted(m.removeprefix('claude-') for m in s['models']))}")
    if deciders:
        out.append(f"{'skip decisions':<20}{deciders:>8.2f}")
    out.append(f"{'total':<20}{total:>8.2f}")
    if rewrites:
        out += ["", "Cache written again after a pause:", *rewrites]
    again = sorted(((len(v), f) for f, v in reads.items() if len(v) > 1), reverse=True)
    out += ["", f"Files read: {len(reads)}. Read again in another session: {len(again)}"]
    out += [f"  {n} sessions  {f}" for n, f in again[:15]]
    big = sorted((b for s in steps.values() for b in s["big"]), key=lambda b: -b["chars"])[:10]
    if big:
        out += ["", "Largest tool results (text: about 4 characters a token):"]
        out += [f"  {'image' if IMAGE.search(str(b['target'])) else k(b['chars'] / 4):>6}  {b['name']}  "
                f"{str(b['target'])[:90]}" for b in big]
    return "\n".join(out)
