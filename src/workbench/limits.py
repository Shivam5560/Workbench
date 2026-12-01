"""Plan limits: how much of each subscription window is used, and when it resets.

- Claude Code starts every request with a rate_limit_event holding its windows (5-hour, weekly, ...). Workbench
  keeps the latest one a step saw, so it is as fresh as the last Claude request Workbench made.
- Codex writes its rate_limits into its session logs (<CODEX_HOME>/sessions) with every token count; the newest
  log is read, so Codex runs outside Workbench count too.
- GitHub Copilot bills per premium request. Its session logs (<COPILOT_HOME>/session-state) count the requests and
  AI credits each session used, but not the plan's allowance, so it shows this month's use and the reset date.
A window: {name, used (0..1), resets_at (unix seconds or None), status}; Copilot's has used None and a count."""
from __future__ import annotations

import calendar
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from workbench.paths import app_home

CLAUDE_NAMES = {"five_hour": "5-hour", "seven_day": "Weekly", "seven_day_opus": "Weekly Opus",
                "seven_day_sonnet": "Weekly Sonnet", "overage": "Extra usage"}
TAIL = 256 * 1024  # bytes read from the end of a Codex log


def _file() -> Path:
    return app_home() / "limits.json"


def note_claude(info: dict) -> None:
    """Keeps a rate_limit_event's rate_limit_info (the CLI's own camelCase keys)."""
    wins = info.get("unifiedWindows") or {}
    if not wins and info.get("rateLimitType"):
        wins = {info["rateLimitType"]: info}
    windows = [{"name": CLAUDE_NAMES.get(k, k.replace("_", " ")), "used": w.get("utilization"),
                "resets_at": w.get("resetsAt"), "status": w.get("status") or info.get("status")}
               for k, w in wins.items()]
    if not windows:
        return
    snap = {"at": time.time(), "status": info.get("status"), "windows": windows}
    try:
        _file().write_text(json.dumps(snap), encoding="utf-8")
    except OSError:
        pass  # a readout, never worth failing a step over


def claude() -> dict | None:
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _window_name(minutes: int | None) -> str:
    return {300: "5-hour", 10080: "Weekly", 43200: "30-day"}.get(minutes or 0) or (
        f"{round(minutes / 60)}-hour" if minutes else "Limit")


def codex() -> dict | None:
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    logs = sorted((home / "sessions").glob("*/*/*/*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)[:3]
    for log in logs:  # the newest log may have no token count yet
        try:
            with log.open("rb") as f:
                f.seek(max(f.seek(0, 2) - TAIL, 0))
                lines = f.read().splitlines()
        except OSError:
            continue
        for line in reversed(lines):
            if b'"rate_limits"' not in line:
                continue
            try:
                o = json.loads(line)
                rl = (o.get("payload") or {}).get("rate_limits") or {}
            except ValueError:
                continue
            reached = rl.get("rate_limit_reached_type")
            windows = [{"name": _window_name(w.get("window_minutes")), "used": (w.get("used_percent") or 0) / 100,
                        "resets_at": w.get("resets_at"),
                        "status": "rejected" if (w.get("used_percent") or 0) >= 100 else "allowed"}
                       for w in (rl.get("primary"), rl.get("secondary")) if w]
            if windows:
                return {"at": log.stat().st_mtime, "status": "rejected" if reached else "allowed",
                        "windows": windows, "plan": rl.get("plan_type")}
    return None


_seen: dict[Path, tuple[float, float, float]] = {}  # log -> (mtime, premium requests, AI credits)


def _copilot_session(log: Path) -> tuple[float, float]:
    """(premium requests, AI credits) a session used: its shutdown snapshot, else its latest checkpoint."""
    reqs = credits = 0.0
    try:
        for line in log.read_bytes().splitlines():
            if b"usage_checkpoint" not in line and b"accountingSnapshot" not in line:
                continue
            d = json.loads(line).get("data") or {}
            a = d.get("accountingSnapshot") or d
            reqs = float(a.get("totalPremiumRequestCost", a.get("totalPremiumRequests")) or reqs)
            credits = float(a.get("totalNanoAiu") or 0) / 1e9 or credits
    except (OSError, ValueError, AttributeError):
        pass
    return reqs, credits


def copilot() -> dict | None:
    """This month's premium requests and AI credits (GitHub resets them on the 1st, 00:00 UTC)."""
    home = Path(os.environ.get("COPILOT_HOME") or Path.home() / ".copilot")
    now = datetime.now(timezone.utc)
    start = calendar.timegm((now.year, now.month, 1, 0, 0, 0))
    nxt = calendar.timegm((now.year + now.month // 12, now.month % 12 + 1, 1, 0, 0, 0))
    reqs = credits = last = 0.0
    for log in (home / "session-state").glob("*/events.jsonl"):
        try:
            m = log.stat().st_mtime
        except OSError:
            continue
        if m < start:  # ponytail: a session spanning the 1st counts wholly in the month it last wrote
            continue
        hit = _seen.get(log)
        if not hit or hit[0] != m:
            hit = _seen[log] = (m, *_copilot_session(log))
        reqs, credits, last = reqs + hit[1], credits + hit[2], max(last, m)
    if not (home / "session-state").is_dir():  # Copilot has never run here
        return None
    return {"at": last or time.time(), "status": "allowed", "windows": [{"name": "This month", "used": None, "count": reqs,
                                                          "credits": round(credits, 2), "resets_at": nxt,
                                                          "status": "allowed"}]}


def read(agents: list[str] | None = None) -> dict:
    get = {"claude-code": claude, "codex": codex, "github-copilot": copilot}
    return {a: f() for a, f in get.items() if agents is None or a in agents}


_LIMIT_WORDS = re.compile(r"quota|rate.?limit|usage limit|limit reached|hit your limit|premium request|exceeded"
                          r"|insufficient", re.I)
WHO = {"claude-code": "Claude Code", "codex": "Codex", "github-copilot": "GitHub Copilot"}


def hit(agent: str | None, error: str | None) -> dict | None:
    """{message, resets_at} when the agent's plan limit is what stopped a step, else None. A fresh reading that
    shows a used-up window counts; so does an error in the vendor's own limit words."""
    if not agent or agent not in WHO:
        return None
    snap = {"claude-code": claude, "codex": codex, "github-copilot": copilot}[agent]()
    fresh = snap and time.time() - snap["at"] <= 600  # an old reading says nothing about this error
    full = [w for w in (snap or {}).get("windows", []) if w.get("used") is not None
            and (w.get("status") == "rejected" or w["used"] >= 1)] if fresh else []
    if not full and not (error and _LIMIT_WORDS.search(error)):
        return None
    if full:
        w = max(full, key=lambda w: w.get("resets_at") or 0)
        what, at = f"{w['name'].lower()} limit is", w.get("resets_at")
    elif agent == "github-copilot":
        what, at = "premium requests look", ((snap or {}).get("windows") or [{}])[0].get("resets_at")
    else:
        what, at = "plan limit is", None
    when = f"It resets {time.strftime('%a %d %b, %H:%M', time.localtime(at))}" if at else "Its reset time is not known"
    return {"resets_at": at,
            "message": f"{WHO[agent]}'s {what} used up. {when}. ({error or 'no message'})"}


def explain(agent: str | None, error: str | None) -> str | None:
    """A step's error, said plainly when the agent's plan limit is what stopped it."""
    h = hit(agent, error)
    return h["message"] if h else error
