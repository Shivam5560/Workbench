"""Open questions to the run owner ("Your turn"), each answered through a future.

A future resolves to (decision, extra): the note for a gate, the values for input and question, else None."""
from __future__ import annotations

import asyncio
from typing import Any, Literal
from uuid import uuid4

AskKind = Literal["permission", "folder", "gate", "check_failed", "budget", "input", "question"]
DECISIONS: dict[str, tuple[str, ...]] = {
    "permission": ("allow_once", "always", "deny"),
    "folder": ("allow_once", "always", "deny"),
    "gate": ("approve", "send_back"),
    "check_failed": ("retry", "stop"),
    "budget": ("raise", "stop"),
    "input": ("submit",),
    "question": ("answer", "skip"),
}
LIVE_KINDS = ("permission", "folder", "question")  # asks a provider call waits on; not graph interrupts


class AskRegistry:
    def __init__(self) -> None:
        self._asks: dict[str, dict] = {}
        self._futures: dict[str, asyncio.Future] = {}

    def open(self, run_id: int, kind: AskKind, step_id: str, payload: dict,
             ask_id: str | None = None) -> tuple[str, asyncio.Future]:
        """`ask_id` re-opens an ask by its old id (after a restart)."""
        ask_id = ask_id or uuid4().hex
        self._asks[ask_id] = {"ask_id": ask_id, "run_id": run_id, "kind": kind, "step_id": step_id,
                              "payload": payload}
        self._futures[ask_id] = asyncio.get_running_loop().create_future()
        return ask_id, self._futures[ask_id]

    def get(self, ask_id: str) -> dict:
        """KeyError if the ask is unknown or already answered."""
        return self._asks[ask_id]

    def find(self, run_id: int, kind: str, step_id: str) -> tuple[str, asyncio.Future] | None:
        for a in self._asks.values():
            if (a["run_id"], a["kind"], a["step_id"]) == (run_id, kind, step_id):
                return a["ask_id"], self._futures[a["ask_id"]]
        return None

    def resolve(self, ask_id: str, value: Any) -> None:
        del self._asks[ask_id]
        fut = self._futures.pop(ask_id)
        if not fut.done():
            fut.set_result(value)

    def discard(self, ask_id: str) -> None:
        """Forget one ask and cancel whoever waits on it; no error if it is unknown."""
        self._asks.pop(ask_id, None)
        fut = self._futures.pop(ask_id, None)
        if fut:
            fut.cancel()

    def is_open(self, ask_id: str) -> bool:
        return ask_id in self._asks

    def drop(self, run_id: int) -> list[str]:
        """Forget a run's asks (stop/close) and cancel whoever waits on them."""
        ids = [i for i, a in self._asks.items() if a["run_id"] == run_id]
        for i in ids:
            del self._asks[i]
            self._futures.pop(i).cancel()
        return ids

    def pending(self, run_id: int) -> list[dict]:
        return [{k: v for k, v in a.items() if k != "run_id"} for a in self._asks.values() if a["run_id"] == run_id]
