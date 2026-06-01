"""In-process pub/sub for streaming case + transcript events to all WS clients,
plus an in-memory registry of cases that currently have an active live call.

Single broker instance lives on app.state. Subscribers get an asyncio.Queue and
will see every event emitted after they joined.
"""

from __future__ import annotations

import asyncio
from typing import Any

# Cases that are currently being talked to by a voice agent. Populated by the
# /cases/{id}/call_started and /cases/{id}/call_ended endpoints. Not persisted
# to SQLite because liveness is purely runtime state.
ACTIVE_CALL_CASE_IDS: set[int] = set()


class EventBroker:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._lock = asyncio.Lock()

    async def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=1000)
        async with self._lock:
            self._subscribers.add(q)
        return q

    async def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        async with self._lock:
            self._subscribers.discard(q)

    async def publish(self, event: dict[str, Any]) -> None:
        # Snapshot subscribers under lock, then deliver lock-free so a slow
        # subscriber can't block fast ones.
        async with self._lock:
            subs = list(self._subscribers)
        for q in subs:
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                # Drop oldest then retry to keep a live UI from stalling everyone.
                try:
                    q.get_nowait()
                    q.put_nowait(event)
                except Exception:
                    pass

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)


broker = EventBroker()
