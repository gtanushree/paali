"""One plant's log and its current state, kept in step.

Conversations, the scheduler and the API all write through this: an appended event is
stamped with the plant's clock, stored, and applied to the in-memory state at once, so the
caller always reads what it just wrote. `refresh()` picks up events other processes wrote.
"""

import asyncio
from collections.abc import Callable
from datetime import datetime

from paali.domain.events import DomainEvent, Event
from paali.log.store import Store, utc_now
from paali.views.plant import PlantState, apply, fold


class PlantLog:
    def __init__(
        self,
        store: Store,
        state: PlantState,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self.store = store
        self.state = state
        self._clock = clock
        self._lock = asyncio.Lock()

    @classmethod
    async def load(
        cls, store: Store, plant_id: str, clock: Callable[[], datetime] = utc_now
    ) -> "PlantLog":
        return cls(store, fold(plant_id, await store.events(plant_id)), clock)

    @property
    def plant_id(self) -> str:
        return self.state.plant_id

    def now(self) -> datetime:
        """Plant time: real time, plus the offset a sandbox plant's demo clock has been moved by."""
        return self._clock() + self.state.clock_offset

    async def record(self, event: DomainEvent, actor: str) -> Event:
        async with self._lock:
            await self._refresh()
            stored = await self.store.append(self.plant_id, event, actor, self.now())
            # Read back rather than apply directly: another process may have appended between
            # our read and our write, and folding skips anything below the head it has seen.
            await self._refresh()
            return stored

    async def refresh(self) -> None:
        async with self._lock:
            await self._refresh()

    async def _refresh(self) -> None:
        for event in await self.store.events(self.plant_id, after_seq=self.state.head_seq):
            apply(self.state, event)
