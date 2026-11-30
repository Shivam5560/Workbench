"""GitHub Copilot provider: `copilot -p … --output-format=json`. Assumptions (GitHub's programmatic reference, 2026-11-29):

- `--no-ask-user`: never wait for input. `--allow-tool=read,write` (Decision 1): file tools only, so shell commands
  and URLs are denied, because -p mode can't ask. `--add-dir` for each folder it may use; Copilot's path check
  covers reads and writes alike, so a folder allowed "read only" can be written by Copilot too. Folders set to
  ask or never are not passed.
- The prompt goes into a file under app home and -p names that file: no prompt on the command line.
  ponytail: an app-home path containing % would still be expanded by a .cmd shim.
- `--resume=<id>` continues a session. The id comes from an event's sessionId, else from the
  "copilot --resume=<id>" hint Copilot prints when it ends.
- The JSONL schema is not published: parse_copilot reads what it recognises by type-name pattern (assistant
  message / reasoning, tool *start*, *error, usage) and skips the rest. Copilot reports no dollars: cost is 0.
"""
from __future__ import annotations

import re
import shutil
import tempfile
from pathlib import Path

from workbench.paths import app_home
from workbench.pipeline import AgentName
from workbench.providers.base import AgentEvent, Ask, OnEvent, StepRequest, StepResult
from workbench.providers.cli import Acc, CliProvider, tool

_RESUME = re.compile(r"--resume[= ]([\w-]{6,})")
_VERBS = {"bash": "Ran", "shell": "Ran", "powershell": "Ran", "view": "Read", "read": "Read", "edit": "Edited",
          "str_replace": "Edited", "create": "Created", "write": "Created"}
_ARG_KEYS = ("command", "path", "file_path", "pattern", "url")


def _text(d: dict) -> str | None:
    v = d.get("content", d.get("text"))
    return v if isinstance(v, str) and v else None


def parse_copilot(obj: dict, acc: Acc) -> list[AgentEvent]:
    t = str(obj.get("type", "")).lower()
    d = obj["data"] if isinstance(obj.get("data"), dict) else obj
    out: list[AgentEvent] = []
    sid = d.get("sessionId") or obj.get("sessionId")
    if isinstance(sid, str) and sid and sid != acc.session:
        acc.session = sid
        out.append(AgentEvent("session", {"session_id": sid}))
    u = d.get("usage")
    if isinstance(u, dict):
        acc.tokens += sum(v for k, v in u.items() if isinstance(v, int) and "token" in k.lower() and "cache" not in k.lower())
    if "delta" in t:  # streamed chunks: the whole message follows
        return out
    text = _text(d)
    if t.startswith("assistant") and "reason" in t and text:
        out.append(AgentEvent("thinking", {"text": text}))
    elif t.startswith("assistant") and "message" in t and text:
        acc.summary = text
        out.append(AgentEvent("text", {"text": text}))
    elif "tool" in t and "start" in t:
        name = str(d.get("toolName") or d.get("name") or "tool")
        args = d.get("arguments") if isinstance(d.get("arguments"), dict) else {}
        out.append(tool(_VERBS.get(name.lower(), name), next((str(args[k]) for k in _ARG_KEYS if k in args), "")))
    elif t == "error" or t.endswith(".error"):
        acc.error = text or str(d.get("message") or "GitHub Copilot reported an error")
    return out


class CopilotProvider(CliProvider):
    name: AgentName = "github-copilot"
    exe = "copilot"
    label = "GitHub Copilot"

    def __init__(self, base: list[str] | None = None, prompts: Path | None = None):
        super().__init__(base)
        self.prompts = prompts

    def parse(self, obj: dict, acc: Acc) -> list[AgentEvent]:
        return parse_copilot(obj, acc)

    def session_from(self, acc: Acc, stderr: str) -> str | None:
        m = _RESUME.search("\n".join(acc.plain) + "\n" + stderr)
        return m.group(1) if m else None

    def _prompt_file(self, name: str, text: str) -> Path:
        base = self.prompts or app_home() / "prompts"
        base.mkdir(parents=True, exist_ok=True)
        d = Path(tempfile.mkdtemp(dir=base))  # its own folder: Copilot gets write access to it (--add-dir)
        f = d / (re.sub(r"[^\w.-]", "_", name) + ".md")
        f.write_text(text, encoding="utf-8")
        return f

    def _args(self, f: Path, dirs: list[Path], resume: str | None, model: str | None = None) -> list[str]:
        args = ["-p", f"Your instructions for this step are in the file {f}. Read that file, then do what it says.",
                "--output-format=json", "--no-ask-user", "--allow-tool=read", "--allow-tool=write", f"--add-dir={f.parent}"]
        args += [f"--add-dir={d}" for d in dirs]
        if model:
            args.append(f"--model={model}")
        return args + ([f"--resume={resume}"] if resume else [])

    async def _go(self, name: str, text: str, dirs: list[Path], resume: str | None, cwd: Path,
                  on_event: OnEvent, key: tuple, model: str | None = None) -> StepResult:
        f = self._prompt_file(name, text)
        try:
            return await self._run(self._args(f, dirs, resume, model), None, cwd, on_event, key)
        finally:
            shutil.rmtree(f.parent, ignore_errors=True)

    async def run_step(self, req: StepRequest, on_event: OnEvent, ask: Ask) -> StepResult:
        dirs = [f.path for f in req.folders if f.access in ("read", "rw") and f.path.is_dir()]
        return await self._go(f"{req.run_id}-{req.step_id}", req.prompt, dirs, req.resume_session, req.cwd,
                              on_event, (req.run_id, req.step_id), req.model)

    async def follow_up(self, session_id: str, cwd: Path, text: str, on_event: OnEvent, folders=()) -> StepResult:
        r = await self._go(f"follow-{session_id}", text, [], session_id, cwd, on_event, ("follow-up", session_id))
        if r.session_id is None:
            r.session_id = session_id
        return r
