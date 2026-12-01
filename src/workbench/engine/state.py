"""Run state kept in the checkpoint: ids, statuses, decisions only (no transcript text)."""
from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, Protocol, TypedDict

from workbench.pipeline import Step

Status = Literal["wait", "run", "ask", "done", "failed", "skipped"]


class RunState(TypedDict):
    run_id: int
    # dict-merge reducers: parallel branches write these in the same superstep
    status: Annotated[dict[str, Status], operator.or_]
    sessions: Annotated[dict[str, str], operator.or_]
    rework: int
    note: str | None
    values: Annotated[dict[str, Any], operator.or_]  # input step answers; old checkpoints lack it


def initial_state(run_id: int) -> RunState:
    return {"run_id": run_id, "status": {}, "sessions": {}, "rework": 0, "note": None, "values": {}}


class StepRunner(Protocol):
    async def agent(self, step: Step, state: RunState) -> dict: ...
    async def check(self, step: Step, state: RunState) -> tuple[int, str]: ...  # exit code, output
