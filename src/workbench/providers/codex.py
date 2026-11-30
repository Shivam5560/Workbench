"""Codex provider: `codex exec --json`, one process per step. Assumptions (Codex docs, 2026-11-29):

- The prompt goes on stdin (`-`). `--skip-git-repo-check`: a workbench project need not be a git repo.
- `--sandbox workspace-write` (Decision 1): Codex may change files in the step's folder and in linked folders set
  to read and write (`--add-dir`), with no network. Exec mode never stops to ask. Its sandbox lets it read
  anywhere, so "read only" and "never" cannot keep it out of a folder; folders set to ask are not passed.
- `codex exec [options] resume <id> -` continues a session (resume after a failure, follow-ups).
- Events: thread.started{thread_id}, turn.completed{usage}, turn.failed{error.message}, error{message},
  item.completed{item: agent_message | reasoning | command_execution | file_change | mcp_tool_call | web_search}.
  Unknown types are skipped. Codex reports tokens, not dollars: cost is 0.
"""
from __future__ import annotations

from pathlib import Path

from workbench.pipeline import AgentName
from workbench.providers.base import AgentEvent, Ask, OnEvent, StepRequest, StepResult
from workbench.providers.cli import Acc, CliProvider, tool

_CHANGE = {"add": "Created", "update": "Edited", "delete": "Deleted"}


def parse_codex(obj: dict, acc: Acc) -> list[AgentEvent]:
    t = obj.get("type")
    if t == "thread.started" and obj.get("thread_id"):
        acc.session = str(obj["thread_id"])
        return [AgentEvent("session", {"session_id": acc.session})]
    if t == "turn.completed":
        u = obj.get("usage") or {}
        acc.tokens += int(u.get("input_tokens") or 0) + int(u.get("output_tokens") or 0)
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
        if effort:  # Codex tops out at xhigh
            args += ["-c", f"model_reasoning_effort={'xhigh' if effort == 'max' else effort}"]
        for d in dirs:
            args += ["--add-dir", str(d)]
        if resume:
            args += ["resume", resume]
        return args + ["-"]

    async def run_step(self, req: StepRequest, on_event: OnEvent, ask: Ask) -> StepResult:
        dirs = [f.path for f in req.folders if f.access == "rw" and f.path.is_dir()]
        return await self._run(self._args(dirs, req.resume_session, req.model, req.effort), req.prompt, req.cwd, on_event,
                               (req.run_id, req.step_id))

    async def follow_up(self, session_id: str, cwd: Path, text: str, on_event: OnEvent, folders=()) -> StepResult:
        r = await self._run(self._args([], session_id), text, cwd, on_event, ("follow-up", session_id))
        if r.session_id is None:
            r.session_id = session_id
        return r
