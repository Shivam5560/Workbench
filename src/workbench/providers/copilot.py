"""GitHub Copilot provider: `copilot -p … --output-format=json`. Assumptions (GitHub's programmatic reference, 2026-11-29):

- `--no-ask-user`: never wait for input. `--allow-tool=read,write` (Decision 1): file tools only. URLs are denied,
  because -p mode can't ask; `--deny-tool=shell` because Copilot runs commands it deems read-only without asking. `--add-dir` for each folder it may use; Copilot's path check
  covers reads and writes alike, so a folder allowed "read only" can be written by Copilot too. Folders set to
  ask or never are not passed.
- The prompt goes into a file under app home and -p names that file: no prompt on the command line.
  ponytail: an app-home path containing % would still be expanded by a .cmd shim.
- `--resume=<id>` continues a session. The id comes from an event's sessionId, else from the
  "copilot --resume=<id>" hint Copilot prints when it ends.
- The JSONL schema is not published: parse_copilot reads what it recognises by type-name pattern (assistant
  message / reasoning, tool *start* / *complete*, *error) and skips the rest. Checked against CLI 1.0.117.
- Tokens and cost come from the session's event log (<COPILOT_HOME>/session-state/<id>/events.jsonl): every
  request has a session.usage_record with tokens by kind and the rate billed, in nano AI credits per batch.
  1 AI credit = $0.01 (GitHub's usage-based billing).
- `copilot --headless --stdio` `models.list` gives the models this account may pick.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path

from workbench import usage
from workbench.paths import app_home
from workbench.pipeline import AgentName
from workbench.providers.base import AgentEvent, Ask, OnEvent, StepRequest, StepResult
from workbench.providers.cli import Acc, CliProvider, rpc, tool

_RESUME = re.compile(r"--resume[= ]([\w-]{6,})")
_VERBS = {"bash": "Tried to run", "shell": "Tried to run", "powershell": "Tried to run", "glob": "Searched for",
          "grep": "Searched for", "view": "Read", "read": "Read", "edit": "Edited",
          "str_replace": "Edited", "create": "Created", "write": "Created"}
_ARG_KEYS = ("command", "path", "file_path", "pattern", "url")
_USD_PER_CREDIT = 0.01
# a lean step leaves these out of the model's context; shell tools are denied anyway
_LEAN_OUT = ("bash,read_bash,stop_bash,list_bash,write_bash,powershell,read_powershell,stop_powershell,"
             "list_powershell,write_powershell,web_fetch,task,fetch_copilot_cli_documentation,search_code_subagent")
_TOKEN_TYPES = {"input": "input", "cache_read": "cached", "cache_write": "write", "output": "output"}
_PATCH = re.compile(r"^\*\*\* (Add|Update|Delete) File: (.+?)\s*$", re.M)
_PATCH_VERBS = {"Add": "Created", "Update": "Edited", "Delete": "Deleted"}


def _text(d: dict) -> str | None:
    v = d.get("content", d.get("text"))
    return v if isinstance(v, str) and v else None


def session_log(session_id: str | None) -> Path | None:
    if not session_id or not re.fullmatch(r"[\w-]+", session_id):
        return None
    root = Path(os.environ.get("COPILOT_HOME") or Path.home() / ".copilot")
    return root / "session-state" / session_id / "events.jsonl"


def copilot_usage(log: Path, offset: int) -> list[dict]:
    """The usage records written after byte `offset`, one row per model and rate."""
    try:
        with log.open("rb") as h:
            h.seek(offset)
            lines = h.read().splitlines()
    except OSError:
        return []
    rows = []
    for line in lines:
        if b'"session.usage_record"' not in line:
            continue
        try:
            u = json.loads(line)["data"]["usage"]
            by_model: dict[str, tuple[dict, dict, list]] = {}
            for d in u["copilotUsage"]["tokenDetails"]:
                kind = _TOKEN_TYPES.get(d["tokenType"])
                if kind is None:
                    continue
                counts, rates, usd = by_model.setdefault(d.get("model") or u.get("model") or "unknown model",
                                                         ({}, {}, [0.0]))
                per_token = d["costPerBatch"] / d["batchSize"] / 1e9 * _USD_PER_CREDIT
                counts[kind] = counts.get(kind, 0) + d["tokenCount"]
                rates[kind] = round(per_token * 1e6, 6)
                usd[0] += d["tokenCount"] * per_token
        except (ValueError, KeyError, TypeError, ZeroDivisionError):
            continue
        rows += [usage.row(m, *(c.get(k, 0) for k in usage.KINDS), usd[0], [r.get(k, 0.0) for k in usage.KINDS])
                 for m, (c, r, usd) in by_model.items()]
    return usage.merge(rows)


def parse_copilot(obj: dict, acc: Acc) -> list[AgentEvent]:
    t = str(obj.get("type", "")).lower()
    d = obj["data"] if isinstance(obj.get("data"), dict) else obj
    out: list[AgentEvent] = []
    sid = d.get("sessionId") or obj.get("sessionId")
    if isinstance(sid, str) and sid and sid != acc.session:
        acc.session = sid
        out.append(AgentEvent("session", {"session_id": sid}))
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
        raw = d.get("arguments")
        args = raw if isinstance(raw, dict) else {}
        target = next((str(args[k]) for k in _ARG_KEYS if k in args), "")
        patched = _PATCH.findall(raw) if isinstance(raw, str) else []  # apply_patch sends the patch itself
        if patched:
            target = ", ".join(path for _, path in patched)
            out += [tool(_PATCH_VERBS[kind], path) for kind, path in patched]
        else:
            out.append(tool(_VERBS.get(name.lower(), name), target))
        acc.calls[str(d.get("toolCallId"))] = target or name
    elif "tool" in t and "complete" in t and d.get("success") is False:
        e = d.get("error")
        if isinstance(e, dict) and e.get("code") == "denied":
            out.append(tool("Blocked", acc.calls.get(str(d.get("toolCallId")), "a tool call"), "denied"))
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

    def _args(self, f: Path, dirs: list[Path], resume: str | None, model: str | None = None,
              effort: str | None = None, context: str = "full") -> list[str]:
        args = ["-p", f"Your instructions for this step are in the file {f}. Read that file, then do what it says.",
                "--output-format=json", "--no-ask-user", "--allow-tool=read", "--allow-tool=write",
                "--deny-tool=shell", f"--add-dir={f.parent}"]
        args += [f"--add-dir={d}" for d in dirs]
        if model:
            args.append(f"--model={model}")
        if effort:
            args.append(f"--reasoning-effort={effort}")
        if context == "lean":  # "project" is the same as "full" here: Copilot can't leave out only personal setup
            args += ["--disable-builtin-mcps", f"--excluded-tools={_LEAN_OUT}"]
        return args + ([f"--resume={resume}"] if resume else [])

    async def _go(self, name: str, text: str, dirs: list[Path], resume: str | None, cwd: Path,
                  on_event: OnEvent, key: tuple, model: str | None = None, effort: str | None = None,
                  context: str = "full") -> StepResult:
        log = session_log(resume)
        offset = log.stat().st_size if log and log.is_file() else 0
        f = self._prompt_file(name, text)
        try:
            r = await self._run(self._args(f, dirs, resume, model, effort, context), None, cwd, on_event, key)
        finally:
            shutil.rmtree(f.parent, ignore_errors=True)
        log = session_log(r.session_id or resume)
        r.usage = copilot_usage(log, offset) if log else []
        r.cost_usd, r.tokens = usage.totals(r.usage)
        return r

    async def models(self) -> list[dict]:
        cmd = self._cmd()
        if cmd is None:
            raise RuntimeError(self.available()[1])
        async with rpc(cmd + ["--headless", "--stdio", "--no-auto-update"], framed=True) as (call, _):
            got = await call("models.list", {})
        out = [{"id": m["id"], "name": m.get("name") or m["id"],
                "description": f"{m['billing']['multiplier']}x cost" if (m.get("billing") or {}).get("multiplier") else "",
                "efforts": list(m.get("supportedReasoningEfforts") or []), "default": False}
               for m in got.get("models") or [] if (m.get("policy") or {}).get("state") != "disabled"]
        if got.get("auto") and not any(m["id"] == "auto" for m in out):
            out.insert(0, {"id": "auto", "name": "Auto", "description": "Copilot picks the model", "efforts": [],
                           "default": False})
        return out

    async def run_step(self, req: StepRequest, on_event: OnEvent, ask: Ask) -> StepResult:
        dirs = [f.path for f in req.folders if f.access in ("read", "rw") and f.path.is_dir()]
        return await self._go(f"{req.run_id}-{req.step_id}", req.prompt, dirs, req.resume_session, req.cwd,
                              on_event, (req.run_id, req.step_id), req.model, req.effort, req.context)

    async def follow_up(self, session_id: str, cwd: Path, text: str, on_event: OnEvent, folders=(),
                        model: str | None = None, effort: str | None = None,
                        context: str = "full") -> StepResult:
        r = await self._go(f"follow-{session_id}", text, [], session_id, cwd, on_event, ("follow-up", session_id),
                           model, effort, context)
        if r.session_id is None:
            r.session_id = session_id
        return r
