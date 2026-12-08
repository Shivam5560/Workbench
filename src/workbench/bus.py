"""In-process fan-out of stored events to live subscribers (SSE)."""
from __future__ import annotations

import asyncio
import logging

from workbench.store import Event


class _Subscription:
    # Registers on creation, not on first iteration, so a caller can subscribe, then replay
    # the store, and miss nothing in between (dedupe by seq).
    def __init__(self, subs: set[asyncio.Queue]):
        self._subs = subs
        self._q: asyncio.Queue[Event] = asyncio.Queue()
        subs.add(self._q)

    def __aiter__(self):
        return self

    async def __anext__(self) -> Event:
        return await self._q.get()

    async def aclose(self) -> None:
        self._subs.discard(self._q)

    def __del__(self):
        self._subs.discard(self._q)


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[int | None, set[asyncio.Queue]] = {}  # None: every run
        self.listeners: list = []  # called with every event, in the publisher's turn (e.g. alerts)

    def publish(self, e: Event) -> None:
        for q in (*self._subs.get(e.run_id, ()), *self._subs.get(None, ())):
            q.put_nowait(e)
        for fn in self.listeners:
            try:
                fn(e)
            except Exception:  # a listener never breaks a run
                logging.getLogger(__name__).exception("event listener failed")

    def subscribe(self, run_id: int) -> _Subscription:
        return _Subscription(self._subs.setdefault(run_id, set()))

    def subscribe_all(self) -> _Subscription:
        return _Subscription(self._subs.setdefault(None, set()))
