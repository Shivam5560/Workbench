from __future__ import annotations

import asyncio
from pathlib import Path

from workbench.pipeline import AgentName
from workbench.providers.base import (
    Ask, AgentEvent, FolderAsk, OnEvent, PermissionAsk, QuestionAsk, StepRequest, StepResult,
)


class FakeProvider:
    """Scripted provider for tests and demo mode."""

    def __init__(self, script: dict[str, list[AgentEvent | PermissionAsk | StepResult]],
                 name: AgentName = "claude-code", delay: float = 0.0):
        self.script = script
        self.name = name
        self.delay = delay  # seconds between scripted items (demo mode)
        self.steered: list[tuple[str, str]] = []
        self.requests: list[StepRequest] = []
        self.answers: list = []  # what each scripted QuestionAsk came back with
        self._cancelled: set[tuple[int, str]] = set()

    def available(self) -> tuple[bool, str]:
        return True, "fake"

    async def run_step(self, req: StepRequest, on_event: OnEvent, ask: Ask) -> StepResult:
        self.requests.append(req)
        key = (req.run_id, req.step_id)
        result = StepResult(True, f"fake-{req.step_id}", 0.0, 0, "done")
        for item in self.script.get(req.step_id, []):
            await asyncio.sleep(self.delay)  # 0 still yields so a concurrent cancel() can land
            if key in self._cancelled:
                self._cancelled.discard(key)
                return StepResult(False, None, 0.0, 0, "", error="cancelled")
            if isinstance(item, StepResult):
                return item
            if isinstance(item, QuestionAsk):
                self.answers.append(await ask(item))
            elif isinstance(item, (PermissionAsk, FolderAsk)):
                await ask(item)
            else:
                await on_event(item)
        if key in self._cancelled:
            self._cancelled.discard(key)
            return StepResult(False, None, 0.0, 0, "", error="cancelled")
        return result

    async def steer(self, run_id: int, step_id: str, text: str) -> None:
        self.steered.append((step_id, text))

    async def models(self) -> list[dict]:
        return []

    async def follow_up(self, session_id: str, cwd: Path, text: str, on_event: OnEvent, folders=(),
                        model: str | None = None, effort: str | None = None,
                        context: str = "full") -> StepResult:
        await on_event(AgentEvent("text", {"text": f"fake follow-up: {text}"}))
        return StepResult(True, session_id, 0.0, 0, "done")

    async def cancel(self, run_id: int, step_id: str) -> None:
        self._cancelled.add((run_id, step_id))
