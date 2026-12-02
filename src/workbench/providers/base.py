from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

from workbench.linked import LinkedFolder
from workbench.pipeline import AgentName

Decision = Literal["allow_once", "always", "deny"]


@dataclass
class PermissionAsk:
    step_id: str
    tool: str
    input: dict
    rule: str


@dataclass
class FolderAsk:
    """An agent reaches into a linked folder set to "ask", or wants to write where it was only allowed to read."""
    step_id: str
    folder: LinkedFolder
    write: bool
    tool: str


@dataclass
class QuestionAsk:
    """The agent's AskUserQuestion call: questions as the tool gave them (question, header, options, multiSelect)."""
    step_id: str
    questions: list[dict]


@dataclass
class AgentEvent:
    kind: Literal["text", "thinking", "tool", "tool_result", "session"]
    # tool: {verb, target, meta, diff: [add, del] | None}; session: {session_id}
    data: dict


@dataclass
class StepRequest:
    run_id: int
    step_id: str
    prompt: str
    cwd: Path
    folders: list[LinkedFolder]  # the step's linked folders, each with its project access level (D13)
    resume_session: str | None
    budget_usd: float | None
    fenced: list[LinkedFolder] = field(default_factory=list)  # never/read-only folders the step doesn't name (I1)
    model: str | None = None  # the step's model; None = the agent's own setting
    effort: str | None = None  # low|medium|high|xhigh|max; None = the agent's own setting
    context: str = "full"  # full|project|lean: how much of the agent's usual setup to load


@dataclass
class StepResult:
    ok: bool
    session_id: str | None
    cost_usd: float
    tokens: int
    summary: str
    error: str | None = None
    usage: list[dict] = field(default_factory=list)  # rows by model and rate (workbench.usage)
    cumulative: bool = False  # `usage` covers the whole session so far; the engine takes this call's share
    no_turn: bool = False  # the session ended before any turn (e.g. it could not be continued)
    context: dict | None = None  # what filled the context: {calls, first, peak, largest: [{name, target, chars}]}


OnEvent = Callable[[AgentEvent], Awaitable[None]]
# a Decision for permission and folder asks; for a question, the answers {question: answer} or None (skipped)
Ask = Callable[[PermissionAsk | FolderAsk | QuestionAsk], Awaitable[Any]]


class Provider(Protocol):
    name: AgentName

    def available(self) -> tuple[bool, str]: ...
    async def run_step(self, req: StepRequest, on_event: OnEvent, ask: Ask) -> StepResult: ...
    async def steer(self, run_id: int, step_id: str, text: str) -> None: ...  # ValueError: this agent can't be steered
    # folders: the project's never and read-only folders, enforced where the agent can (Claude Code)
    async def follow_up(self, session_id: str, cwd: Path, text: str, on_event: OnEvent,
                        folders: list[LinkedFolder] = (), model: str | None = None,
                        effort: str | None = None, context: str = "full") -> StepResult: ...
    # [{id ("" = the agent's own default), name, description, efforts: [str], default: bool}]
    async def models(self) -> list[dict]: ...
    async def cancel(self, run_id: int, step_id: str) -> None: ...
