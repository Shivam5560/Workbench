"""The run report: a markdown summary of a run to attach to a ticket or a pull request.

The project owns its format: `report.md` next to the pipeline (e.g. `.claude/pipelines/report.md`), with
{{ placeholders }}. Without one, DEFAULT is used. Each claim carries its evidence: a check's command and exit code,
a review's decision and who made it, the changes as git reports them."""
from __future__ import annotations

import re
import time
from pathlib import Path

from workbench.slots import _git, plan_slot
from workbench.store import Store

TEMPLATE = "report.md"
CHECK_TAIL = 1500  # characters of a check's output shown as evidence
OUTPUT_TAIL = 4000

DEFAULT = """# {{ title }}

Run {{ run }} of **{{ pipeline }}** · {{ status }} · branch `{{ branch }}`
Started {{ started }} · took {{ duration }} · cost {{ cost }} ({{ tokens }} tokens)

## Summary
{{ summary }}

## Steps
{{ steps }}

## Checks (evidence)
{{ checks }}

## Reviews and hand-offs
{{ reviews }}

## Changes
{{ changes }}

{{ commits }}

## Inputs
{{ inputs }}
"""

PLACE = re.compile(r"\{\{\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*\}\}")


def template_path(project: Path, pipeline_file: str) -> Path:
    return (Path(project) / pipeline_file).parent / TEMPLATE


def _ts(t: float | None) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t)) if t else "–"


def _dur(secs: float) -> str:
    secs = int(secs)
    return f"{secs // 3600}h {secs % 3600 // 60}m" if secs >= 3600 else f"{secs // 60}m {secs % 60}s"


def _cell(s: str) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def _fence(text: str) -> str:
    return "```\n" + text.replace("```", "`\u200b``").rstrip() + "\n```"


def _git_parts(project: Path, branch: str | None, started: float) -> tuple[str, str]:
    """(changes, commits) as git tells them; empty outside git."""
    try:
        slot = plan_slot(project, branch)
    except Exception:
        return "", ""
    cwd = slot.cwd
    if not (cwd / ".git").exists() and _git(cwd, "rev-parse", "--git-dir", check=False).returncode != 0:
        return "", ""
    base = "HEAD"
    if slot.worktree:
        head = _git(project, "rev-parse", "HEAD", check=False).stdout.strip()
        mb = _git(cwd, "merge-base", "HEAD", head, check=False).stdout.strip() if head else ""
        base = mb or "HEAD"
    stat = _git(cwd, "diff", "--stat", "--no-color", base, check=False).stdout.strip()
    new = [x for x in _git(cwd, "ls-files", "-o", "--exclude-standard", check=False).stdout.splitlines() if x]
    changes = _fence(stat) if stat else ""
    if new:
        changes += ("\n\n" if changes else "") + "New files not yet committed: " + ", ".join(f"`{x}`" for x in new[:30])
    rng = [f"{base}..HEAD"] if slot.worktree and base != "HEAD" else [f"--since=@{int(started)}"]
    log = _git(cwd, "log", "--oneline", "--no-color", *rng, check=False).stdout.strip()
    commits = "Commits:\n" + _fence(log) if log else ""
    return changes, commits


def parts(store: Store, snap: dict) -> dict[str, str]:
    run, steps = snap["run"], snap["steps"]
    rid = run["id"]
    events = store.events(rid)
    names = {s["id"]: s["name"] for s in steps}
    end = run["ended_at"] or time.time()
    p: dict[str, str] = {
        "title": run["title"], "run": str(rid), "pipeline": Path(run["pipeline_file"]).stem, "status": run["status"],
        "branch": run["branch"] or "this folder", "started": _ts(run["started_at"]), "ended": _ts(run["ended_at"]),
        "duration": _dur(end - run["started_at"]), "cost": f"${run['cost_usd']:.2f}", "tokens": f"{run['tokens']:,}",
    }
    rows = ["| # | Station | Kind | Status | Time | Cost |", "|---|---|---|---|---|---|"]
    for s in steps:
        who = f" ({s['assign']})" if s.get("assign") else ""
        rows.append(f"| {s['no']} | {_cell(s['name'])}{_cell(who)} | {s['type']} | {s['status']}"
                    f"{' (carried)' if s.get('carried_from') else ''} | {_dur(s['secs']) if s['secs'] else '–'} | "
                    f"${s['cost']:.2f} |")
    p["steps"] = "\n".join(rows)

    checks = []
    for s in steps:
        if s["type"] != "check":
            continue
        recs = [r for r in store.transcript(rid, s["id"]) if r.get("kind") == "check"]
        if not recs:
            continue
        r = recs[-1]
        where = f" on {r['machine']}" if r.get("machine") else ""
        verdict = "passed" if r.get("exit") == 0 else f"failed (exit {r.get('exit')})"
        tries = f", {len(recs)} runs" if len(recs) > 1 else ""
        checks.append(f"- **{s['name']}** {verdict}{tries}: `{r.get('run')}`{where} at {_ts(r.get('ts'))}\n\n"
                      + _fence((r.get("output") or "")[-CHECK_TAIL:] or "(no output)"))
    p["checks"] = "\n\n".join(checks) or "No checks ran."

    reviews, asks = [], {}
    for e in events:
        if e.kind == "ask" and e.data.get("kind") == "gate":
            asks[e.data["ask_id"]] = e.step_id
        elif e.kind == "answer" and e.data.get("ask_id") in asks and e.data.get("decision") in ("approve", "send_back"):
            who = e.data.get("by") or "the run owner"
            what = "Approved" if e.data["decision"] == "approve" else "Sent back"
            note = f": \u201c{e.data['note']}\u201d" if e.data.get("note") else ""
            reviews.append(f"- {what} **{names.get(e.step_id, e.step_id)}**, by {who}, {_ts(e.ts)}{note}")
        elif e.kind == "handoff":
            reviews.append(f"- Handed **{names.get(e.step_id, e.step_id)}** to {e.data.get('to_name') or e.data.get('to')}, {_ts(e.ts)}")
        elif e.kind == "returned":
            reviews.append(f"- {e.data.get('to_name') or e.data.get('to')} {e.data.get('words', 'returned the work')} "
                           f"(**{names.get(e.step_id, e.step_id)}**), {_ts(e.ts)}")
    p["reviews"] = "\n".join(reviews) or "No reviews or hand-offs."

    values = dict(run.get("inputs") or {})
    for e in events:
        if e.kind == "input":
            values.update(e.data.get("values") or {})
    shown = []
    for k, v in values.items():
        if isinstance(v, list):
            v = ", ".join(Path(x).name if isinstance(x, str) and ("/" in x or "\\" in x) else str(x) for x in v)
        shown.append(f"- **{k}**: {_cell(v)}")
    p["inputs"] = "\n".join(shown) or "None."

    outputs: dict[str, str] = {}
    for e in events:
        if e.kind == "output" and e.step_id:
            outputs[e.step_id] = e.data.get("text", "")
    for sid, text in outputs.items():
        p[f"{sid}.output"] = text[-OUTPUT_TAIL:]
    last_agent = next((s["id"] for s in reversed(steps) if s["type"] in ("agent", "action") and s["id"] in outputs), None)
    p["summary"] = outputs[last_agent][-OUTPUT_TAIL:] if last_agent else "No agent step has finished yet."
    changes, commits = _git_parts(Path(run["project_path"]), run["branch"], run["started_at"])
    p["changes"], p["commits"] = changes or "No changes.", commits
    return p


def fill(template: str, values: dict[str, str]) -> str:
    """Each known {{ name }} is put in, in one pass; unknown ones stay as written."""
    return PLACE.sub(lambda m: values.get(m.group(1), m.group(0)), template)


def render(store: Store, snap: dict) -> tuple[str, str | None]:
    """(markdown, the template file used or None for the built-in one)."""
    run = snap["run"]
    f = template_path(Path(run["project_path"]), run["pipeline_file"])
    try:
        tpl, used = f.read_text(encoding="utf-8"), str(f.relative_to(run["project_path"]))
    except (OSError, UnicodeDecodeError, ValueError):
        tpl, used = DEFAULT, None
    return re.sub(r"\n{3,}", "\n\n", fill(tpl, parts(store, snap))).strip() + "\n", used
