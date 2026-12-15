"""Claude Code provider over the Claude Agent SDK.

Spike (claude-agent-sdk 0.2.189, read from site-packages, 2026-11-26). The brief's SDK facts
held; details the brief left open, and every difference:
- ThinkingBlock(thinking, signature); ToolUseBlock(id, name, input);
  ToolResultBlock(tool_use_id, content: str | list[dict] | None, is_error).
- Session id: the init message is SystemMessage(subtype="init", data={"session_id": ...});
  ResultMessage.session_id and AssistantMessage.session_id also carry it.
- ResultMessage.total_cost_usd and .usage are both optional (None) -> cost 0 / tokens 0.
- ToolResultBlocks arrive in UserMessage.content, not AssistantMessage (emitted as "tool_result").
- No public "is the CLI there" API: available() calls SubprocessCLITransport._find_cli (private),
  which prefers the bundled CLI, then a native claude.exe on PATH (Windows) / `claude`.
- can_use_tool's context is ToolPermissionContext(signal, suggestions, tool_use_id, ...); unused here.
- Differences from the brief: none in names or signatures. allowed_tools is deliberately never
  set (gated tools are never pre-allowed).

Secret denial is a PreToolUse hook, not can_use_tool (re-read from 0.2.189 types.py, 2026-11-27):
- can_use_tool only runs for calls nothing else decided; allow rules from settings files (an
  "Always allow" written to settings.local.json) shadow it (types.py CanUseToolShadowedWarning:
  "To gate every tool call, use a PreToolUse hook").
- ClaudeAgentOptions.hooks: dict[HookEvent, list[HookMatcher]]. HookMatcher(matcher: str | None
  = None [None = every tool], hooks: list[HookCallback], timeout: float | None, on_failure:
  "continue" | "block" | None). on_failure="block" makes a hook that raises / returns None block
  the call (fail closed); a CLI too old to honor it raises CLIConnectionError on connect.
- HookCallback = async (input: HookInput, tool_use_id: str | None, context: HookContext) ->
  HookJSONOutput. PreToolUseHookInput carries tool_name and tool_input; HookContext is {signal}.
- Output: {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision":
  "allow" | "deny" | "ask" | "defer", "permissionDecisionReason": str}}; a hook with no opinion
  returns {}.
- So: deny_secrets is on every client (run_step and follow_up); can_use_tool stays for the asks.

Linked folders (D13), against 0.2.189 types.py (2026-11-29):
- Folders set to read or rw in project settings go in add_dirs (--add-dir) from the start.
- FolderGuard.hook (PreToolUse, next to deny_secrets) denies "never" folders and writes into read-only ones before
  settings allow rules can shadow it, and answers "ask" for folders set to ask, so the call reaches can_use_tool.
- can_use_tool raises a FolderAsk; an allowed folder joins the session via PermissionResultAllow(updated_permissions=
  [PermissionUpdate(type="addDirectories", destination="session")]). ToolPermissionContext.blocked_path (a Bash
  command reaching outside the allowed directories) counts as a path too.

AskUserQuestion (live, 2026-11-30, tests/test_claude_live.py): a PreToolUse hook answering "ask" sends the call
to can_use_tool even with an AskUserQuestion allow rule; PermissionResultAllow(updated_input={..., "answers":
{question: label}}) reaches the agent as the answer (the deny-message fallback works too). ANSWERS_VIA_INPUT = True.
A step can invoke a plugin skill (ponytail:ponytail-help) with the shipped setting_sources.
"""
from __future__ import annotations

import asyncio
import difflib
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from workbench import limits, usage
from workbench.linked import LinkedFolder, folder_of
from workbench.pipeline import AgentName
from workbench.providers.base import (
    Ask, AgentEvent, FolderAsk, OnEvent, PermissionAsk, QuestionAsk, StepRequest, StepResult,
)
from workbench.security import is_secret_path
from workbench.settings_local import rule_for

try:
    from claude_agent_sdk import (
        AgentDefinition, AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient, CLINotFoundError, HookMatcher, RateLimitEvent, ResultMessage,
        SystemMessage, TaskNotificationMessage, TaskStartedMessage, TaskUpdatedMessage, TextBlock, ThinkingBlock,
        ToolResultBlock, ToolUseBlock, UserMessage,
    )
    from claude_agent_sdk.types import TERMINAL_TASK_STATUSES
    from claude_agent_sdk._internal.transport.subprocess_cli import SubprocessCLITransport
    from claude_agent_sdk.types import PermissionResultAllow, PermissionResultDeny, PermissionUpdate
    _SDK_ERROR = ""
except ImportError as _e:  # SDK missing: import must not crash; available() reports it
    _SDK_ERROR = str(_e)
    CLINotFoundError = Exception  # type: ignore[assignment,misc]

SUBAGENT_TYPES = ("local_agent", "local_workflow")  # the SDK's own choice (_internal/query.py DEFERRING_TASK_TYPES)
LIVE_EVERY_S = 2.0  # the closest two live cost estimates for one step may be
WAKE_WAIT_S = 5.0  # after a turn in which a subagent ended: how long the wake-up turn may take to start
FOLLOW_UP_WAIT_S = 600.0  # Stop can't reach a follow-up, so it waits this long for a quiet subagent at most
VERBS = {"Read": "Read", "Edit": "Edited", "MultiEdit": "Edited", "Write": "Created",
         "Grep": "Searched for", "Glob": "Searched for", "Bash": "Ran"}
_TARGET_KEYS = ("file_path", "path", "notebook_path", "pattern", "command")
_PATH_KEYS = ("file_path", "path", "notebook_path", "pattern", "glob")
SECRET_MSG = "Secrets are off limits in Workbench."
SKIP_MSG = "The user skipped this question. Go on with your recommended option and say which one you picked."
ANSWERS_VIA_INPUT = True  # Task 1 live result; False answers through the deny message instead


def _find_cli() -> str:
    return SubprocessCLITransport(prompt="", options=ClaudeAgentOptions())._find_cli()


def _count(old: str, new: str) -> list[int]:
    d = [ln[0] for ln in difflib.ndiff(old.splitlines(), new.splitlines()) if ln[0] in "+-"]
    return [d.count("+"), d.count("-")]


def _diff(name: str, inp: dict) -> list[int] | None:
    if name == "Edit":
        return _count(inp.get("old_string", ""), inp.get("new_string", ""))
    if name == "MultiEdit":
        c = [_count(e.get("old_string", ""), e.get("new_string", "")) for e in inp.get("edits", [])]
        return [sum(x[0] for x in c), sum(x[1] for x in c)]
    if name == "Write":
        return [len(str(inp.get("content", "")).splitlines()), 0]
    return None


def _trim(v, n: int = 4000):
    """The tool's input for the transcript: long strings cut to n chars."""
    if isinstance(v, str):
        return v[:n]
    if isinstance(v, dict):
        return {k: _trim(x, n) for k, x in v.items()}
    if isinstance(v, list):
        return [_trim(x, n) for x in v]
    return v


def to_events(msg) -> list[AgentEvent]:
    """A subagent's records carry "agent": the id of the Agent call that started it, so its transcript can be
    shown apart from the main agent's."""
    out = _events(msg)
    parent = getattr(msg, "parent_tool_use_id", None)
    for e in out:
        if parent:
            e.data["agent"] = parent
        if isinstance(msg, AssistantMessage) and e.kind != "subagent":
            e.data["model"] = msg.model
    return out


class LiveUsage:
    """Tokens and an estimated cost while the step runs, from each API response's usage. Claude Code splits one
    response into a message per block, all carrying its usage, so each response counts once, at its latest.
    The step's real totals replace this when it ends; a model without list rates adds tokens but no dollars."""

    def __init__(self):
        self.seen: dict[str, tuple[int, float]] = {}
        self.at = 0.0

    def add(self, msg) -> dict | None:
        """The running {tokens, usd} when it is time to show it again, else None."""
        u = getattr(msg, "usage", None) if isinstance(msg, AssistantMessage) else None
        if not u:
            return None
        cc = u.get("cache_creation") or {}
        w1 = int(cc.get("ephemeral_1h_input_tokens") or 0)
        counts = [int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens",
                                               "cache_creation_input_tokens", "output_tokens")]
        rates = usage.claude_rates(msg.model, counts[2] - w1, w1)
        r = dict(zip(usage.KINDS, counts))
        self.seen[msg.message_id or str(id(msg))] = (sum(counts), usage.cost(r, rates) if rates else 0.0)
        now = time.monotonic()
        if now - self.at < LIVE_EVERY_S:
            return None
        self.at = now
        return {"tokens": sum(t for t, _ in self.seen.values()), "usd": sum(d for _, d in self.seen.values())}


class ContextStats:
    """What filled the main agent's context during one call: its size at each response, and the largest tool
    results that entered it. A subagent's context is its own, so its messages are left out."""

    def __init__(self):
        self.sizes: dict[str, int] = {}
        self.tools: dict[str, tuple[str, str]] = {}
        self.results: list[dict] = []

    def add(self, msg) -> None:
        if getattr(msg, "parent_tool_use_id", None):
            return
        blocks = msg.content if isinstance(msg, (AssistantMessage, UserMessage)) and isinstance(msg.content, list) else []
        u = getattr(msg, "usage", None) if isinstance(msg, AssistantMessage) else None
        if u:
            self.sizes[msg.message_id or str(id(msg))] = sum(int(u.get(k) or 0) for k in _TOKEN_KEYS[:3])
        for b in blocks:
            if isinstance(b, ToolUseBlock):
                self.tools[b.id] = (b.name, next((str(b.input[k]) for k in _TARGET_KEYS if k in b.input), "")[:200])
            elif isinstance(b, ToolResultBlock) and b.tool_use_id in self.tools:
                name, target = self.tools[b.tool_use_id]
                self.results.append({"name": name, "target": target, "chars": len(str(b.content or ""))})

    def report(self) -> dict | None:
        sizes = list(self.sizes.values())
        if not sizes:
            return None
        return {"calls": len(sizes), "first": sizes[0], "peak": max(sizes), "last": sizes[-1],
                "largest": sorted(self.results, key=lambda r: -r["chars"])[:5]}


def _events(msg) -> list[AgentEvent]:
    if isinstance(msg, TaskStartedMessage):  # background shells (local_bash) can run forever: not tracked
        return [AgentEvent("subagent", {"id": msg.task_id, "name": msg.description, "status": "started",
                                        "tool_use_id": msg.tool_use_id})] \
            if msg.task_type in SUBAGENT_TYPES else []
    if isinstance(msg, (TaskNotificationMessage, TaskUpdatedMessage)):
        status = msg.status if isinstance(msg, TaskNotificationMessage) else (msg.patch or {}).get("status")
        if status not in TERMINAL_TASK_STATUSES:
            return []
        return [AgentEvent("subagent", {"id": msg.task_id, "name": "", "status": "stopped" if status == "killed" else status})]
    if isinstance(msg, SystemMessage):
        if msg.subtype == "informational" and msg.data.get("content"):  # e.g. "... blocked by hook: ..."
            return [AgentEvent("text", {"text": str(msg.data["content"])})]
        sid = msg.data.get("session_id")
        return [AgentEvent("session", {"session_id": sid})] if msg.subtype == "init" and sid else []
    if isinstance(msg, UserMessage) and isinstance(msg.content, list):
        return [AgentEvent("tool_result", {"tool_use_id": b.tool_use_id, "is_error": bool(b.is_error),
                                           "text": str(b.content or "")[:2000]})
                for b in msg.content if isinstance(b, ToolResultBlock)]
    if not isinstance(msg, AssistantMessage):
        return []
    out: list[AgentEvent] = []
    for b in msg.content:
        if isinstance(b, TextBlock):
            out.append(AgentEvent("text", {"text": b.text}))
        elif isinstance(b, ThinkingBlock):
            out.append(AgentEvent("thinking", {"text": b.thinking}))
        elif isinstance(b, ToolUseBlock):
            target = next((str(b.input[k]) for k in _TARGET_KEYS if k in b.input), "")
            out.append(AgentEvent("tool", {"verb": VERBS.get(b.name, b.name), "target": target,
                                           "meta": None, "id": b.id, "name": b.name,
                                           "diff": _diff(b.name, b.input), "input": _trim(b.input)}))
    return out


def result_to_step(msg, summary: str) -> StepResult:
    rows = _rows(getattr(msg, "model_usage", None) or {})
    u = msg.usage or {}
    # A prompt a UserPromptSubmit hook blocked ends as "success" with no turns; the hook's message is in .result.
    # A usage limit ends as is_error with subtype "success"; the real message is in .result.
    error = (msg.result or msg.subtype) if msg.is_error else (
        (msg.result or "The agent did not run: the session ended before any turn.") if msg.num_turns == 0 else None)
    tokens = usage.totals(rows)[1] if rows else sum(int(u.get(k) or 0) for k in _TOKEN_KEYS)
    return StepResult(error is None, msg.session_id, msg.total_cost_usd or 0.0, tokens, summary, error,
                      rows, cumulative=bool(rows), no_turn=not msg.is_error and msg.num_turns == 0)


# every step runs with Claude Code's own system prompt (the SDK sends an empty one unless asked); the per-folder
# parts move into the first message, so steps can share the cached prefix
# Context is the bill: all a step reads is cache-written once, then re-read on every later call. Run 8's intake and
# spec reached 176k and 231k tokens, mostly from several whole files cat'ed per call.
READ_LEAN = ("Everything you read stays in your context and is billed again on every later turn. Search first, then "
             "read only the line ranges you need; do not print several whole files in one command. If you have the "
             "`Explore` agent, delegate exploring to it: before you read code or documents to learn how something "
             "works, send one per area (several in one message). Give each the question, where to look, what to "
             "leave to the others and what to report back. Then read yourself only the lines your decisions "
             "depend on. Look up a single known file or symbol yourself. Create files with the Write tool, not "
             "shell heredocs. A file you read or wrote stays in your context: don't read it again unless it changed. "
             "Every call sends your whole context again: put related commands in one call, and don't poll.")
SCOUT = ("You find and read code and documents for another agent, which sees only your final reply. Search first "
         "and read what answers the question. Reply with the facts asked for, each with file:line, and quote "
         "exact lines where wording or logic matters. Say what you looked for and did not find. Never guess. "
         "Keep it under 600 words.")
BASH_OUTPUT_CAP = "15000"  # characters a command may print into the context (Claude Code's own default is 30000)
SYSTEM_PROMPT = {"type": "preset", "preset": "claude_code", "exclude_dynamic_sections": True, "append": READ_LEAN}
LEAN_TOOLS = ["Read", "Edit", "Write", "Bash", "Grep", "Glob", "AskUserQuestion"]
# what still comes from your own settings file when a step doesn't load it: guardrails, sign-in and model
_CARRIED = ("permissions", "apiKeyHelper", "awsAuthRefresh", "awsCredentialExport", "forceLoginMethod", "model",
            "effortLevel", "sandbox")


def carried_settings() -> tuple[str | None, dict[str, str]]:
    """(settings JSON, environment) taken from ~/.claude/settings.json for the project and lean levels: deny rules,
    PreToolUse hooks, sign-in and model stay; plugins, skills and every other hook are left out."""
    f = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"
    try:
        own = json.loads(f.read_text(encoding="utf-8"))
        keep = {k: own[k] for k in _CARRIED if k in own}
        guards = (own.get("hooks") or {}).get("PreToolUse")
        if guards:
            keep["hooks"] = {"PreToolUse": guards}
        env = {str(k): str(v) for k, v in (own.get("env") or {}).items()}  # not in the JSON: it can hold keys
    except FileNotFoundError:
        return None, {}
    except (OSError, ValueError, AttributeError) as e:  # running without someone's deny rules is not an option
        raise RuntimeError(f"Couldn't read {f} to carry your permissions into this step: {e}") from e
    return (json.dumps(keep) if keep else None), env


_TOKEN_KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")


def _rows(model_usage: dict) -> list[dict]:
    """Claude Code's per-model totals for the session so far. It reports the dollars; list rates are shown
    only where they account for them (not for fast mode, long-context tiers and the like)."""
    out = []
    for name, m in model_usage.items():
        model = m.get("canonicalModel") or name
        r = usage.row(model, *(int(m.get(k) or 0) for k in (
            "inputTokens", "cacheReadInputTokens", "cacheCreationInputTokens", "outputTokens")), m.get("costUSD"))
        w1 = int(m.get("cacheCreationEphemeral1hInputTokens") or 0)
        rates = usage.claude_rates(model, r["write"] - w1, w1)
        if rates and r["usd"] is not None and abs(usage.cost(r, rates) - r["usd"]) <= 0.01 * r["usd"] + 1e-6:
            r["rates"] = dict(zip(usage.KINDS, rates))
        out.append(r)
    return out


async def list_models() -> list[dict]:
    """What this person's Claude Code offers, as its own model picker would."""
    client = ClaudeSDKClient(ClaudeAgentOptions(setting_sources=["user"]))
    await client.connect()
    try:
        info = await client.get_server_info() or {}
    finally:
        await client.disconnect()
    return [{"id": "" if m["value"] == "default" else m["value"], "name": m.get("displayName") or m["value"],
             "description": m.get("description") or "",
             "efforts": list(m.get("supportedEffortLevels") or []) if m.get("supportsEffort") else [],
             "default": m["value"] == "default"} for m in info.get("models") or []]


_READS = {"Read", "Grep", "Glob", "LS", "NotebookRead"}
_WRITES = {"Edit", "MultiEdit", "Write", "NotebookEdit"}


def _targets(tool: str, inp: dict) -> list[str]:
    """Every path-like argument; for Bash, the command's words with quotes removed (`.en''v` reads as .env).
    ponytail: no hex-quoted or variable expansion."""
    vals = [str(inp[k]) for k in _PATH_KEYS if k in inp]
    if tool == "Bash":
        cmd = re.sub(r"[\"'`]", "", str(inp.get("command", "")))
        vals += [w for w in re.split(r"[\s;|&<>()=]+", cmd) if w]
    return vals


def _touches_secret(tool: str, inp: dict) -> bool:
    return any(is_secret_path(v) for v in _targets(tool, inp))


# Commands that only read. Auto mode still hands some of them to can_use_tool (a chain, or a path outside the
# project); a step in auto mode should not stop to ask for them. find, sed and awk are left out: they can write.
_READ_CMDS = {"grep", "rg", "cat", "head", "tail", "wc", "ls", "sort", "uniq", "cut", "tr", "echo", "pwd", "which",
              "file", "stat", "diff", "tree", "jq", "basename", "dirname", "realpath", "true"}
_READ_GIT = {"log", "show", "diff", "status", "rev-parse", "ls-files", "blame", "grep", "shortlog", "describe"}
_SEPS = {";", "|", "||", "&&", "&"}
_REDIRECTS = {">", ">>", ">&", "&>", "&>>", "<"}
_PUNCT = set("();<>|&")
_EXPANDS = re.compile(r"""\$[\w{'"\\(*@#?!$-]|^[-{].*\{.*(,|\.\.).*\}|^\{.*(,|\.\.).*\}""")  # $X, $'..', {-o,x}


def _can_write(words: list[str]) -> bool:
    """A read command given a flag that writes a file or runs a program. An argument the shell would rewrite
    counts too, as it can turn into such a flag. ponytail: a file named like a flag, picked up by a glob, isn't seen."""
    cmd, args = words[0], words[1:]
    if cmd == "git":
        cmd, args = f"git {args[0]}", args[1:]
    elif cmd not in ("sort", "uniq", "tree", "file", "rg"):
        return False
    if any(_EXPANDS.search(a) for a in args):
        return True
    if cmd == "uniq":  # its second file is the one it writes
        return any(not a.startswith("-") for a in args)
    short, long = {"sort": ("o", ("--o", "--co")), "tree": ("oR", ()), "file": ("C", ("--comp",)),
                   "rg": ("", ("--pre=", "--pre-glob", "--hostname-bin")),
                   "git grep": ("O", ("--op", "--ou", "--ext-d", "--textc"))}.get(cmd, ("", ("--ou", "--ext-d", "--textc")))
    return any((short and re.match(rf"-[A-Za-z]*[{short}]", a)) or (long and a.startswith(long))
               or (cmd == "rg" and a == "--pre") for a in args)


def _read_only(cmd: str) -> bool:
    """Every part of the shell command only reads: known commands without writing flags, no writing redirect,
    no substitution, no operator it doesn't know."""
    if not cmd.strip() or any(c in cmd for c in ("\n", "`", "$(", "<(", ">(")) or "--output" in cmd:
        return False
    lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""  # `echo a#; rm b` runs rm
    try:
        toks = list(lex)
    except ValueError:  # unbalanced quotes
        return False
    words: list[str] = []
    redirect = ""
    for t in toks + [";"]:
        if t in _SEPS:
            if redirect:
                return False
            if words and not (words[0] in _READ_CMDS or (words[0] == "git" and len(words) > 1 and words[1] in _READ_GIT)):
                return False
            if words and _can_write(words):
                return False
            words = []
        elif set(t) <= _PUNCT:
            if t not in _REDIRECTS or redirect or not words:
                return False
            redirect = t
        elif redirect:  # input may be any file; output only away into /dev/null or another stream
            if ">" in redirect and not (t in ("/dev/null", "nul") or (redirect == ">&" and t in ("1", "2"))):
                return False
            redirect = ""
        else:
            words.append(t)
    return True


def _decide(decision: str, why: str) -> dict:
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                   "permissionDecisionReason": why}}


async def deny_secrets(inp: dict, tool_use_id: str | None, ctx) -> dict:
    """PreToolUse hook: runs before settings allow rules, so an "Always allow" cannot reach a secret."""
    return _decide("deny", SECRET_MSG) if _touches_secret(inp.get("tool_name", ""), inp.get("tool_input") or {}) else {}


async def ask_questions(inp: dict, tool_use_id: str | None, ctx) -> dict:
    """PreToolUse hook: "ask" sends AskUserQuestion to can_use_tool even when an allow rule would pass it."""
    return _decide("ask", "a question for the person running this pipeline")         if inp.get("tool_name") == "AskUserQuestion" else {}


# A screenshot costs about one token per 750 pixels and stays in the context, re-read on every later call. Run 2's
# QA screenshots were 2200x1440, about 4.6k tokens each (measured); at 1280 px on the long side they are about 1.4k.
IMAGE_EDGE = 1280
_IMAGE = re.compile(r"\.(png|jpe?g)$", re.I)


def shrunk(path: Path) -> Path | None:
    """A copy of an image at most IMAGE_EDGE pixels on its long side, kept in the temp folder; None when it is no
    larger, is not a PNG or JPEG, or this machine has no `sips` (macOS)."""
    sips = shutil.which("sips")
    if not sips or not _IMAGE.search(path.name) or not path.is_file():
        return None
    st = path.stat()
    key = hashlib.sha1(f"{path}|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:16]
    out = Path(tempfile.gettempdir()) / "workbench-images" / f"{key}{path.suffix.lower()}"
    if out.is_file():
        return out
    got = subprocess.run([sips, "-g", "pixelWidth", "-g", "pixelHeight", str(path)], capture_output=True, text=True,
                         timeout=30).stdout
    if max((int(n) for n in re.findall(r"pixel(?:Width|Height): (\d+)", got)), default=0) <= IMAGE_EDGE:
        return None
    out.parent.mkdir(exist_ok=True)
    subprocess.run([sips, "-Z", str(IMAGE_EDGE), str(path), "--out", str(out)], capture_output=True, timeout=30)
    return out if out.is_file() else None


def shrink_images(cwd: Path):
    """PreToolUse hook: Read of a large image in the project reads a smaller copy instead. The project's own file is
    never changed, and a path outside the project is left to the other hooks and the permission check."""
    root = Path(cwd).resolve()

    async def hook(inp: dict, tool_use_id: str | None, ctx) -> dict:
        t = inp.get("tool_input") or {}
        if inp.get("tool_name") != "Read" or not t.get("file_path"):
            return {}
        p = (root / t["file_path"]).resolve()
        if not p.is_relative_to(root):
            return {}
        try:
            out = await asyncio.to_thread(shrunk, p)
        except (OSError, ValueError, subprocess.SubprocessError):  # a slow or failing sips: read the original
            out = None
        if out is None:
            return {}
        return {"hookSpecificOutput": {**_decide("allow", f"a copy at most {IMAGE_EDGE} px wide")["hookSpecificOutput"],
                                       "updatedInput": {**t, "file_path": str(out)}}}
    return hook


class FolderGuard:
    """A step's linked folders. `level` starts at each folder's project setting, and an ask answered in this step
    raises it for the rest of the step (Decision 4). `setting` keeps the project setting: a folder set to read only
    refuses writes, while a folder set to ask asks again before its first write. `folders` also holds the project's
    never and read-only folders the step doesn't name, so those hold too; only `named` ones become add_dirs."""

    def __init__(self, cwd: Path, folders: list[LinkedFolder], named: list[LinkedFolder] | None = None):
        self.cwd, self.folders = Path(cwd), list(folders)
        self.named = list(self.folders if named is None else named)
        self.setting = {f.path: f.access for f in self.folders}
        self.level = dict(self.setting)

    def add_dirs(self) -> list[Path]:
        return [f.path for f in self.named if f.access in ("read", "rw") and f.path.is_dir()]

    def hits(self, tool: str, inp: dict, blocked: str | None = None) -> list[LinkedFolder]:
        """Every linked folder the call touches (the deepest match for each path)."""
        out: list[LinkedFolder] = []
        for t in _targets(tool, inp) + ([blocked] if blocked else []):
            f = folder_of(t, self.cwd, self.folders)
            if f is not None and f not in out:
                out.append(f)
        return out

    def refusal(self, fs: list[LinkedFolder], tool: str) -> str | None:
        """The strictest refusal among the folders: never first, then a write into a read-only folder."""
        for f in fs:
            if self.level[f.path] == "never":
                return f"{f.shown} is off limits for this project."
        for f in fs:
            if self.level[f.path] == "read" and tool in _WRITES and self.setting[f.path] != "ask":
                return f"{f.shown} is read only for this project."
        return None

    def must_ask(self, f: LinkedFolder, tool: str) -> bool:
        lvl = self.level[f.path]
        return lvl == "ask" or (lvl == "read" and tool in _WRITES)

    async def hook(self, inp: dict, tool_use_id: str | None, ctx) -> dict:
        tool, ti = inp.get("tool_name", ""), inp.get("tool_input") or {}
        fs = self.hits(tool, ti)
        if not fs:
            return {}
        why = self.refusal(fs, tool)
        if why:
            return _decide("deny", why)
        # "ask" sends the call to can_use_tool even when a settings rule would allow it: the folder card, or for
        # a command in a read-only folder the ordinary command card
        for f in fs:
            if self.must_ask(f, tool) or (self.level[f.path] == "read" and tool not in _READS):
                return _decide("ask", f"linked folder {f.shown}")
        return {}


def make_can_use_tool(step_id: str, ask: Ask, guard: FolderGuard | None = None):
    async def can_use_tool(tool: str, inp: dict, ctx):
        if tool == "AskUserQuestion":
            answers = await ask(QuestionAsk(step_id, inp.get("questions") or []))
            if answers is None:
                return PermissionResultDeny(message=SKIP_MSG)
            if ANSWERS_VIA_INPUT:
                return PermissionResultAllow(updated_input={**inp, "answers": answers})
            return PermissionResultDeny(message="The user answered: " + "; ".join(f"{q}: {a}" for q, a in answers.items()))
        if _touches_secret(tool, inp):
            return PermissionResultDeny(message=SECRET_MSG)
        fs = guard.hits(tool, inp, getattr(ctx, "blocked_path", None)) if guard else []
        if fs:
            why = guard.refusal(fs, tool)
            if why:
                return PermissionResultDeny(message=why)
            write = tool in _WRITES
            for f in fs:
                if guard.must_ask(f, tool):
                    if await ask(FolderAsk(step_id, f, write, tool)) == "deny":
                        return PermissionResultDeny(message=f"The person running this pipeline did not allow {f.shown}.")
                    guard.level[f.path] = "rw" if write else "read"
            if tool in _READS or write:
                return PermissionResultAllow(updated_permissions=[PermissionUpdate(
                    type="addDirectories", directories=[str(f.path) for f in fs], destination="session")])
        if tool == "Bash" and _read_only(str(inp.get("command", ""))):  # secrets and folders were checked above
            return PermissionResultAllow()
        d = await ask(PermissionAsk(step_id, tool, inp, rule_for(tool, inp)))
        if d == "deny":
            return PermissionResultDeny(message="The person running this pipeline declined this action.")
        return PermissionResultAllow()
    return can_use_tool


class ClaudeCodeProvider:
    name: AgentName = "claude-code"

    def __init__(self):
        self._clients: dict[tuple[int, str], ClaudeSDKClient] = {}
        self._steers: dict[tuple[int, str], int] = {}  # steers whose interrupted turn is still draining
        self._in_turn: set = set()  # keys whose agent is mid-turn (not idle, waiting for a subagent)
        self._subs: dict[tuple[int, str], dict] = {}  # each step's running subagents, by task id
        self._cancelled: set[tuple[int, str]] = set()

    def available(self) -> tuple[bool, str]:
        if _SDK_ERROR:
            return False, f"claude-agent-sdk is not installed: {_SDK_ERROR}"
        try:
            return True, _find_cli()
        except CLINotFoundError as e:
            return False, str(e)

    def _options(self, cwd: Path, can_use_tool=None, add_dirs=(), resume=None, budget=None, folder_hook=None,
                 question_hook: bool = False, model: str | None = None, effort: str | None = None,
                 context: str = "full"):
        hooks = [deny_secrets, shrink_images(cwd)] + ([ask_questions] if question_hook else []) + (
            [folder_hook] if folder_hook else [])
        cap = {"BASH_MAX_OUTPUT_LENGTH": os.environ.get("BASH_MAX_OUTPUT_LENGTH") or BASH_OUTPUT_CAP}
        level: dict = {"setting_sources": ["user", "project", "local"], "env": cap}
        if context != "full":
            settings, env = carried_settings()
            # claude.ai connectors are personal, and in a headless session they connect after the first call: each
            # then appends its tool names and instructions mid-conversation (about 12k tokens here, 2026-12-02)
            level = {"setting_sources": ["project", "local"], "settings": settings,
                     "env": {"ENABLE_CLAUDEAI_MCP_SERVERS": "false", **cap, **env}}
        if context == "lean":
            level |= {"strict_mcp_config": True, "skills": [], "tools": list(LEAN_TOOLS)}
        else:  # reading is done on the cheapest model, in its own context: only its answer enters the step's.
            # The name replaces Claude Code's built-in Explore, which on a subscription runs on Opus
            level["agents"] = {"Explore": AgentDefinition(
                description="Read-only explorer of code and documents: answers precise questions with file:line "
                            "facts. Use proactively instead of reading several files yourself.",
                prompt=SCOUT, tools=["Read", "Grep", "Glob"], model="haiku")}
        return ClaudeAgentOptions(
            **level, system_prompt=dict(SYSTEM_PROMPT), cwd=cwd, can_use_tool=can_use_tool,
            add_dirs=list(add_dirs), resume=resume, max_budget_usd=budget, permission_mode="auto", model=model, effort=effort,
            forward_subagent_text=True,
            hooks={"PreToolUse": [HookMatcher(hooks=hooks, on_failure="block")]})

    async def _drive(self, client, prompt: str, on_event: OnEvent, key, ceiling: float | None = None) -> StepResult:
        stats = ContextStats()
        r = await self._turns(client, prompt, on_event, key, ceiling, stats)
        return replace(r, context=stats.report())

    async def _turns(self, client, prompt: str, on_event: OnEvent, key, ceiling: float | None,
                     stats: ContextStats) -> StepResult:
        """Reads turns until the step is over. A turn's result is not the end after a steer (the interrupted turn
        ends in its own result) or while a background subagent it started still runs: its end wakes the agent
        for another turn. A subagent that ended during the last turn may still wake one, so wait briefly for it."""
        session_id, summary, last, grace, waiting, live = None, "", None, False, False, LiveUsage()
        running = self._subs.setdefault(key, {})
        self._in_turn.add(key)
        await client.query(prompt)
        while True:
            it, talked, ended = client.receive_response().__aiter__(), False, False
            while True:
                try:
                    limit = WAKE_WAIT_S if grace else ceiling if waiting else None  # ceiling: no one can Stop a follow-up
                    msg = await (asyncio.wait_for(it.__anext__(), limit) if limit else it.__anext__())
                except asyncio.TimeoutError:
                    return last
                except StopAsyncIteration:  # stream ended with no result: the client was disconnected (cancel)
                    return StepResult(False, session_id, 0.0, 0, summary, error="cancelled")
                grace = waiting = False
                self._in_turn.add(key)
                talked = talked or (isinstance(msg, AssistantMessage) and not msg.parent_tool_use_id)
                if isinstance(msg, RateLimitEvent):
                    limits.note_claude(msg.rate_limit_info.raw)
                stats.add(msg)
                if (est := live.add(msg)) is not None:
                    await on_event(AgentEvent("live", est))
                for e in to_events(msg):
                    if e.kind == "session":
                        session_id = e.data["session_id"]
                    elif e.kind == "text" and not e.data.get("agent"):  # the step's summary is the main agent's
                        summary = e.data["text"]
                    elif e.kind == "subagent":
                        if e.data["status"] != "started" and e.data["id"] not in running:
                            continue  # a shell's end, or a second report of one that ended
                        if e.data["status"] == "started":
                            running[e.data["id"]] = e.data["name"]
                        else:
                            e.data["name"] = running.pop(e.data["id"], None) or e.data["name"]
                            ended = ended or talked  # ended before the agent spoke: it is what woke this turn
                    await on_event(e)
                if isinstance(msg, ResultMessage):
                    self._in_turn.discard(key)
                    break
            r = result_to_step(msg, summary)
            # a wake-up turn can end with no turn at all (a subagent's notice landing as the last turn closed): that
            # is no answer, so the last real one stands and the step keeps waiting for the subagents still running
            if not (r.no_turn and last is not None):
                last = r
            if self._steers.get(key):
                self._steers[key] -= 1
            elif not last.ok:  # an error or the budget ends the step, subagents or not
                return last
            elif running:
                waiting = True
                await on_event(AgentEvent("subagent", {"status": "waiting", "count": len(running)}))
            elif ended:
                grace = True
            else:
                return last

    async def run_step(self, req: StepRequest, on_event: OnEvent, ask: Ask) -> StepResult:
        key = (req.run_id, req.step_id)
        guard = FolderGuard(req.cwd, req.folders + req.fenced, req.folders)
        client = None
        try:
            client = ClaudeSDKClient(self._options(
                req.cwd, make_can_use_tool(req.step_id, ask, guard), guard.add_dirs(), req.resume_session,
                req.budget_usd, guard.hook if guard.folders else None, question_hook=True, model=req.model,
                effort=req.effort, context=req.context))
            self._clients[key] = client
            await client.connect()
            r = await self._drive(client, req.prompt, on_event, key)
        except Exception as e:
            r = StepResult(False, None, 0.0, 0, "", error=str(e))
        finally:
            self._clients.pop(key, None)
            self._steers.pop(key, None)
            self._subs.pop(key, None)
            self._in_turn.discard(key)
            try:
                await client.disconnect()
            except Exception:
                pass
        if key in self._cancelled:
            self._cancelled.discard(key)
            return replace(r, ok=False, error="cancelled")
        return r

    async def steer(self, run_id: int, step_id: str, text: str) -> None:
        key = (run_id, step_id)
        client = self._clients.get(key)
        if client is None:
            return
        # an interrupt stops the subagents too, so while any runs the message only queues for the main agent.
        # ponytail: the queued turn is caught by _drive's wait for the subagents (or its grace after one ends)
        if key in self._in_turn and not self._subs.get(key):  # an idle agent has no turn to interrupt
            self._steers[key] = self._steers.get(key, 0) + 1
            await client.interrupt()
        await client.query(f"A message from the person running this pipeline: {text}\n"
                           "Take it into account and continue the step.")

    async def stop_subagent(self, run_id: int, step_id: str, task_id: str) -> None:
        client = self._clients.get((run_id, step_id))
        if client is None or task_id not in self._subs.get((run_id, step_id), {}):
            raise ValueError("that subagent is not running")
        await client.stop_task(task_id)

    async def models(self) -> list[dict]:
        return await list_models()

    async def commands(self, cwd: Path, context: str = "full") -> list[dict]:
        """The commands a step at this context level would have: Claude Code lists them when it starts, no model call."""
        client = ClaudeSDKClient(self._options(cwd, context=context))
        await client.connect()
        try:
            info = await client.get_server_info() or {}
        finally:
            await client.disconnect()
        return info.get("commands") or []

    async def follow_up(self, session_id: str, cwd: Path, text: str, on_event: OnEvent,
                        folders: list[LinkedFolder] = (), model: str | None = None,
                        effort: str | None = None, context: str = "full") -> StepResult:
        # no one can answer an ask here, so the guard only refuses: never folders, writes into read-only ones
        hook = FolderGuard(cwd, list(folders), []).hook if folders else None
        client = None
        try:
            client = ClaudeSDKClient(self._options(cwd, resume=session_id, folder_hook=hook, model=model,
                                                   effort=effort, context=context))
            await client.connect()
            return await self._drive(client, text, on_event, ("follow-up", session_id), ceiling=FOLLOW_UP_WAIT_S)
        except Exception as e:
            return StepResult(False, session_id, 0.0, 0, "", error=str(e))
        finally:
            self._subs.pop(("follow-up", session_id), None)
            try:
                await client.disconnect()
            except Exception:
                pass

    async def cancel(self, run_id: int, step_id: str) -> None:
        key = (run_id, step_id)
        client = self._clients.get(key)
        if client is None:
            return
        self._cancelled.add(key)
        try:
            await client.interrupt()
        except Exception:
            pass  # the CLI may already be gone; disconnect still cleans up
        try:
            await client.disconnect()
        except Exception:
            pass  # the SDK raises when its process has already exited; there is nothing left to stop
