"""Codex provider: `codex exec --json`, one process per step. Assumptions (Codex docs, 2026-11-29):

- The prompt goes on stdin (`-`). `--skip-git-repo-check`: a workbench project need not be a git repo.
- `--sandbox workspace-write` (Decision 1): Codex may change files in the step's folder and in linked folders set
  to read and write (`--add-dir`), with no network. Exec mode never stops to ask. Its sandbox lets it read
  anywhere, so "read only" and "never" cannot keep it out of a folder; folders set to ask are not passed.
- `codex exec [options] resume <id> -` continues a session (resume after a failure, follow-ups).
- Events: thread.started{thread_id}, turn.completed{usage}, turn.failed{error.message}, error{message},
  item.completed{item: agent_message | reasoning | command_execution | file_change | mcp_tool_call | web_search}.
  Unknown types are skipped.
- Codex reports tokens, not dollars. Its session log (<CODEX_HOME>/sessions/**/*<id>.jsonl) has a running token
  total after every request and the model in use; what a call added is priced at list rates (workbench.usage).
  turn.completed's usage is the whole session's, so it is only used for a new session with no log.
- `codex app-server` `model/list` gives the models and reasoning efforts this account has.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from workbench import usage
from workbench.pipeline import AgentName
from workbench.providers.base import AgentEvent, Ask, OnEvent, StepRequest, StepResult
from workbench.providers.cli import Acc, CliProvider, rpc, tool

_CHANGE = {"add": "Created", "update": "Edited", "delete": "Deleted"}


def session_log(session_id: str | None) -> Path | None:
    if not session_id or not re.fullmatch(r"[\w-]+", session_id):
        return None
    root = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions"
    return next(root.rglob(f"*{session_id}.jsonl"), None)


def _counted(model: str, d: dict) -> dict:
    """Codex's counts as a priced row: its input_tokens include the cached and the cache-written ones."""
    inp, cached, write, out = (int(d.get(k) or 0) for k in (
        "input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens"))
    r = usage.row(model, max(inp - cached - write, 0), cached, write, out, None)
    rates = usage.openai_rates(model, inp)
    if rates:
        r["usd"], r["rates"] = usage.cost(r, rates), dict(zip(usage.KINDS, rates))
    return r


def codex_usage(log: Path, offset: int, model: str | None) -> list[dict]:
    """The requests logged after byte `offset`, each priced by the change in the running total."""
    rows, total, at = [], {}, 0
    try:
        lines = log.read_bytes().splitlines(keepends=True)
    except OSError:
        return []
    for line in lines:
        new, at = at >= offset, at + len(line)
        try:
            o = json.loads(line)
            p = o.get("payload") or {}
            if o.get("type") == "turn_context":
                model = p.get("model") or model
            if p.get("type") != "token_count" or not p.get("info"):
                continue
            now = p["info"]["total_token_usage"]
            added = {k: max(v - total.get(k, 0), 0) for k, v in now.items() if isinstance(v, int)}
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        total = now
        if new and any(added.values()):
            rows.append(_counted(model or "unknown model", added))
    return usage.merge(rows)


def parse_codex(obj: dict, acc: Acc) -> list[AgentEvent]:
    t = obj.get("type")
    if t == "thread.started" and obj.get("thread_id"):
        acc.session = str(obj["thread_id"])
        return [AgentEvent("session", {"session_id": acc.session})]
    if t == "turn.completed":
        acc.usage = obj.get("usage") or {}
        return []
    if t == "turn.failed":
        acc.error = str((obj.get("error") or {}).get("message") or "Codex stopped the turn")
        return []
    if t == "error":
        acc.error = str(obj.get("message") or "Codex reported an error")
        return []
    if t != "item.completed":
        return []
    it = obj.get("item") or {}
    k = it.get("type") or it.get("item_type")
    if k == "agent_message":
        acc.summary = str(it.get("text", ""))
        return [AgentEvent("text", {"text": acc.summary})]
    if k == "reasoning":
        return [AgentEvent("thinking", {"text": str(it.get("text", ""))})]
    if k == "command_execution":
        code = it.get("exit_code")
        return [tool("Ran", str(it.get("command", "")), None if code is None else f"exit {code}")]
    if k == "file_change":
        return [tool(_CHANGE.get(c.get("kind"), "Changed"), str(c.get("path", ""))) for c in it.get("changes") or []]
    if k == "mcp_tool_call":
        return [tool("Called", str(it.get("tool", "")), it.get("server"))]
    if k == "web_search":
        return [tool("Searched the web for", str(it.get("query", "")))]
    return []


class CodexProvider(CliProvider):
    name: AgentName = "codex"
    exe = "codex"
    label = "Codex"

    def parse(self, obj: dict, acc: Acc) -> list[AgentEvent]:
        return parse_codex(obj, acc)

    def _args(self, dirs: list[Path], resume: str | None, model: str | None = None, effort: str | None = None) -> list[str]:
        # no -C: the process runs in cwd already, and the project path stays off a .cmd shim's command line
        args = ["exec", "--json", "--skip-git-repo-check", "--sandbox", "workspace-write"]
        if model:
            args += ["-m", model]
        if effort:
            args += ["-c", f"model_reasoning_effort={effort}"]
        for d in dirs:
            args += ["--add-dir", str(d)]
        if resume:
            args += ["resume", resume]
        return args + ["-"]

    async def _call(self, dirs: list[Path], resume: str | None, model: str | None, effort: str | None, text: str,
                    cwd: Path, on_event: OnEvent, key: tuple) -> StepResult:
        log = session_log(resume)
        offset = log.stat().st_size if log else 0
        seen: dict = {}

        def parse(obj: dict, acc: Acc) -> list[AgentEvent]:
            events = parse_codex(obj, acc)
            if acc.usage:
                seen.update(acc.usage)
            return events

        r = await self._run(self._args(dirs, resume, model, effort), text, cwd, on_event, key, parse)
        log = log or session_log(r.session_id or resume)
        rows = codex_usage(log, offset, model) if log else []
        if not rows and not resume and seen:  # no log: for a new session the stream's total is this call's
            rows = [_counted(model or "unknown model", seen)]
        unpriced = sorted({x["model"] for x in rows if x["usd"] is None})
        if unpriced:
            await on_event(tool("No price for", ", ".join(unpriced), "cost not counted; add it to prices.json"))
        r.usage, (r.cost_usd, r.tokens) = rows, usage.totals(rows)
        return r

    async def run_step(self, req: StepRequest, on_event: OnEvent, ask: Ask) -> StepResult:
        dirs = [f.path for f in req.folders if f.access == "rw" and f.path.is_dir()]
        return await self._call(dirs, req.resume_session, req.model, req.effort, req.prompt, req.cwd, on_event,
                                (req.run_id, req.step_id))

    async def follow_up(self, session_id: str, cwd: Path, text: str, on_event: OnEvent, folders=(),
                        model: str | None = None, effort: str | None = None,
                        context: str = "full") -> StepResult:
        r = await self._call([], session_id, model, effort, text, cwd, on_event, ("follow-up", session_id))
        if r.session_id is None:
            r.session_id = session_id
        return r

    async def models(self) -> list[dict]:
        cmd = self._cmd()
        if cmd is None:
            raise RuntimeError(self.available()[1])
        found, cursor = [], None
        async with rpc(cmd + ["app-server"], framed=False) as (call, notify):
            await call("initialize", {"clientInfo": {"name": "workbench", "version": "1"}})
            await notify("initialized")
            while True:
                page = await call("model/list", {"cursor": cursor} if cursor else {})
                found += page.get("data") or []
                cursor = page.get("nextCursor")
                if not cursor:
                    break
        return [{"id": m["id"], "name": m.get("displayName") or m["id"], "description": m.get("description") or "",
                 "efforts": [e["reasoningEffort"] for e in m.get("supportedReasoningEfforts") or []],
                 "default": bool(m.get("isDefault"))} for m in found if not m.get("hidden")]
