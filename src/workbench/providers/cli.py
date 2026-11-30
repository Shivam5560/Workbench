"""Agents driven as a command-line program that prints JSON lines: Codex and GitHub Copilot.

Neither CLI can stop mid-step to ask (Decision 1), so these providers never call `ask`, and a message during a step
is refused. No prompt ever goes on the command line: on Windows these CLIs are often npm .cmd shims, and cmd.exe
would read quotes, & and % in a prompt as its own syntax."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path

from workbench.pipeline import AgentName
from workbench.procs import kill_tree
from workbench.providers.base import AgentEvent, OnEvent, StepResult


@dataclass
class Acc:
    """What a run's lines have told us so far."""
    session: str | None = None
    usage: dict = field(default_factory=dict)  # the stream's own usage record, if it has one
    summary: str = ""
    error: str | None = None
    plain: list[str] = field(default_factory=list)  # stdout lines that were not JSON
    calls: dict[str, str] = field(default_factory=dict)  # tool call id -> its target


def tool(verb: str, target: str, meta: str | None = None) -> AgentEvent:
    return AgentEvent("tool", {"verb": verb, "target": target, "meta": meta, "diff": None})


_CMD_META = set('&|<>^%"!')


def unsafe_for_cmd(argv: list[str]) -> str | None:
    """When argv[0] is a .cmd/.bat shim, cmd.exe parses the line and Python quotes only arguments with spaces, so
    & | < > ^ % " ! in any argument are read as cmd syntax (a second command, a variable). Returns the first such
    argument (a folder: its --add-dir= prefix dropped), else None."""
    if not argv[0].lower().endswith((".cmd", ".bat")):
        return None
    bad = next((a for a in argv[1:] if _CMD_META & set(a)), None)
    return bad.removeprefix("--add-dir=") if bad else None


def _tail(text: str) -> str:
    return next((ln.strip() for ln in reversed(text.splitlines()) if ln.strip()), "")[:500]


@asynccontextmanager
async def rpc(cmd: list[str], framed: bool):
    """JSON-RPC with a CLI's server mode over its stdin and stdout: one JSON object per line (Codex), or
    Content-Length framed (Copilot). Yields `call(method, params) -> result` and `notify(method)`."""
    proc = await asyncio.create_subprocess_exec(
        *cmd, limit=1 << 24, start_new_session=os.name != "nt", stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    last = 0

    async def send(msg: dict) -> None:
        body = json.dumps({"jsonrpc": "2.0", **msg}).encode()
        proc.stdin.write(b"Content-Length: %d\r\n\r\n%s" % (len(body), body) if framed else body + b"\n")
        await proc.stdin.drain()

    async def receive() -> dict:
        if not framed:
            line = await proc.stdout.readline()
            if not line:
                raise RuntimeError("it closed without answering")
            return json.loads(line)
        size = 0
        while True:
            header = await proc.stdout.readline()
            if not header:
                raise RuntimeError("it closed without answering")
            if header.lower().startswith(b"content-length:"):
                size = int(header.split(b":")[1])
            elif not header.strip() and size:
                return json.loads(await proc.stdout.readexactly(size))

    async def call(method: str, params: dict) -> dict:
        nonlocal last
        last += 1
        await send({"id": last, "method": method, "params": params})
        while True:
            msg = await receive()
            if msg.get("id") == last and "method" not in msg:
                if "error" in msg:
                    raise RuntimeError(str(msg["error"].get("message") or msg["error"]))
                return msg.get("result") or {}

    async def notify(method: str) -> None:
        await send({"method": method})

    try:
        yield call, notify
    finally:
        kill_tree(proc)
        await proc.wait()


class CliProvider:
    name: AgentName
    exe: str    # looked up on PATH
    label: str  # as the person reads it
    line_limit = 1 << 24  # longest JSON line read (16 MiB)

    def __init__(self, base: list[str] | None = None):
        self.base = base  # a command to run instead of `exe` from PATH (tests: a Python stub)
        self._procs: dict[tuple, asyncio.subprocess.Process] = {}
        self._cancelled: set[tuple] = set()

    def _cmd(self) -> list[str] | None:
        if self.base:
            return list(self.base)
        found = shutil.which(self.exe)
        return [found] if found else None

    def available(self) -> tuple[bool, str]:
        cmd = self._cmd()
        return (True, cmd[-1]) if cmd else (False, f"{self.exe} was not found on PATH")

    def parse(self, obj: dict, acc: Acc) -> list[AgentEvent]:
        raise NotImplementedError

    def session_from(self, acc: Acc, stderr: str) -> str | None:
        return None

    async def steer(self, run_id: int, step_id: str, text: str) -> None:
        raise ValueError(f"{self.label} can't take messages during a step. Ask it a follow-up when the step finishes.")

    async def cancel(self, run_id: int, step_id: str) -> None:
        key = (run_id, step_id)
        proc = self._procs.get(key)
        if proc is not None:
            self._cancelled.add(key)
            kill_tree(proc)

    async def _run(self, args: list[str], stdin: str | None, cwd: Path, on_event: OnEvent, key: tuple,
                   parse=None) -> StepResult:
        """Runs the CLI once. Tokens and cost are left at zero: each provider reads them afterwards."""
        cmd = self._cmd()
        if cmd is None:
            return StepResult(False, None, 0.0, 0, "", error=self.available()[1])
        bad = unsafe_for_cmd(cmd + args)
        if bad is not None:  # ponytail: refuse, not quote; running the shim's node target directly would lift this
            return StepResult(False, None, 0.0, 0, "", error=(
                f"{self.label} can't be started with the folder {bad}: Windows would read a character in its name "
                "as a command. Rename the folder, or use Claude Code for this step."))
        acc = Acc()
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd, *args, cwd=cwd, limit=self.line_limit, start_new_session=os.name != "nt",
                stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        except OSError as e:
            return StepResult(False, None, 0.0, 0, "", error=f"could not start {self.exe}: {e}")
        self._procs[key] = proc
        errs = asyncio.create_task(proc.stderr.read())
        try:
            if stdin is not None:
                try:
                    proc.stdin.write(stdin.encode("utf-8"))
                    await proc.stdin.drain()
                    proc.stdin.close()
                except (BrokenPipeError, ConnectionResetError):
                    pass  # the CLI exited early; its stderr says why
            while True:
                try:
                    raw = await proc.stdout.readline()
                except ValueError:  # a line over line_limit
                    kill_tree(proc)
                    acc.error = f"{self.label} printed a line over 16 MiB, so Workbench stopped reading it."
                    break
                if not raw:
                    break
                line = raw.decode("utf-8", errors="replace").strip()
                try:
                    obj = json.loads(line)
                except ValueError:
                    obj = None
                if not isinstance(obj, dict):
                    if line:
                        acc.plain.append(line)
                    continue
                for e in (parse or self.parse)(obj, acc):
                    await on_event(e)
            code = await proc.wait()
            err = (await errs).decode("utf-8", errors="replace")
        except BaseException:  # cancelled (stop) or on_event failed: the CLI must not outlive the step
            kill_tree(proc)
            errs.cancel()
            raise
        finally:
            self._procs.pop(key, None)
            cancelled = key in self._cancelled
            self._cancelled.discard(key)  # also when a task cancel re-raised above
        acc.session = acc.session or self.session_from(acc, err)
        if cancelled:
            return StepResult(False, acc.session, 0.0, 0, acc.summary[:500], error="cancelled")
        ok = code == 0 and acc.error is None
        why = None if ok else acc.error or _tail(err) or f"{self.exe} exited with code {code}"
        return StepResult(ok, acc.session, 0.0, 0, acc.summary[:500], why)
