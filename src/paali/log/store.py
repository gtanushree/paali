"""The event store: an append-only, hash-chained log in SQLite, plus an erasable contacts table.

SQLite (WAL) keeps the pilot and the demo to one file; the schema is plain SQL and moves to
Postgres unchanged in shape. Nothing here updates or deletes an event: triggers refuse it.
Several processes (API, agent) append to the same file; `BEGIN IMMEDIATE` serialises the read
of the chain head and the insert, so two writers can never fork a plant's chain.
"""

import asyncio
import json
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiosqlite

from paali.domain.events import DomainEvent, Event
from paali.log.chain import GENESIS, event_hash, first_broken

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    plant_id TEXT NOT NULL,
    stream TEXT NOT NULL,
    type TEXT NOT NULL,
    payload TEXT NOT NULL,
    actor TEXT NOT NULL,
    at TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    hash TEXT NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS events_by_plant ON events(plant_id, seq);
CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;

-- Personal contact details live outside the log so they can be corrected or erased.
CREATE TABLE IF NOT EXISTS contacts (
    plant_id TEXT NOT NULL,
    person_id TEXT NOT NULL,
    phone TEXT NOT NULL,
    PRIMARY KEY (plant_id, person_id)
);
"""

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


class Store:
    def __init__(self, db: aiosqlite.Connection, clock: Clock = utc_now) -> None:
        self._db = db
        self._clock = clock
        # One connection serves many tasks; appends must not interleave their transactions.
        self._write = asyncio.Lock()

    async def append(
        self, plant_id: str, event: DomainEvent, actor: str, at: datetime | None = None
    ) -> Event:
        payload = event.model_dump(mode="json")
        stamp = at or self._clock()
        stream = event.stream()
        async with self._write:
            return await self._append(plant_id, event.type, stream, payload, actor, stamp)

    async def _append(
        self,
        plant_id: str,
        event_type: str,
        stream: str,
        payload: dict[str, Any],
        actor: str,
        stamp: datetime,
    ) -> Event:
        await self._db.execute("BEGIN IMMEDIATE")
        try:
            async with self._db.execute(
                "SELECT hash FROM events WHERE plant_id = ? ORDER BY seq DESC LIMIT 1",
                (plant_id,),
            ) as cur:
                row = await cur.fetchone()
            prev = row[0] if row else GENESIS
            digest = event_hash(prev, plant_id, stream, event_type, payload, actor, stamp)
            cur = await self._db.execute(
                "INSERT INTO events (plant_id, stream, type, payload, actor, at, prev_hash, hash)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    plant_id,
                    stream,
                    event_type,
                    json.dumps(payload, ensure_ascii=False),
                    actor,
                    stamp.isoformat(),
                    prev,
                    digest,
                ),
            )
            seq = cur.lastrowid
            await self._db.commit()
        except BaseException:
            await self._db.rollback()
            raise
        assert seq is not None
        return Event(
            seq=seq,
            plant_id=plant_id,
            stream=stream,
            type=event_type,
            payload=payload,
            actor=actor,
            at=stamp,
            prev_hash=prev,
            hash=digest,
        )

    async def events(self, plant_id: str, after_seq: int = 0) -> list[Event]:
        async with self._db.execute(
            "SELECT seq, plant_id, stream, type, payload, actor, at, prev_hash, hash"
            " FROM events WHERE plant_id = ? AND seq > ? ORDER BY seq",
            (plant_id, after_seq),
        ) as cur:
            rows = await cur.fetchall()
        return [
            Event(
                seq=r[0],
                plant_id=r[1],
                stream=r[2],
                type=r[3],
                payload=json.loads(r[4]),
                actor=r[5],
                at=datetime.fromisoformat(r[6]),
                prev_hash=r[7],
                hash=r[8],
            )
            for r in rows
        ]

    async def head_seq(self, plant_id: str) -> int:
        async with self._db.execute(
            "SELECT COALESCE(MAX(seq), 0) FROM events WHERE plant_id = ?", (plant_id,)
        ) as cur:
            row = await cur.fetchone()
        return int(row[0]) if row else 0

    async def plants(self) -> list[str]:
        async with self._db.execute("SELECT DISTINCT plant_id FROM events") as cur:
            rows = await cur.fetchall()
        return [r[0] for r in rows]

    async def verify(self, plant_id: str) -> int | None:
        """The seq of the first broken event, or None if the plant's chain is intact."""
        return first_broken(await self.events(plant_id))

    # --- contacts (erasable personal data) --------------------------------

    async def set_phone(self, plant_id: str, person_id: str, phone: str) -> None:
        await self._db.execute(
            "INSERT INTO contacts (plant_id, person_id, phone) VALUES (?, ?, ?)"
            " ON CONFLICT(plant_id, person_id) DO UPDATE SET phone = excluded.phone",
            (plant_id, person_id, phone),
        )
        await self._db.commit()

    async def phone(self, plant_id: str, person_id: str) -> str | None:
        async with self._db.execute(
            "SELECT phone FROM contacts WHERE plant_id = ? AND person_id = ?",
            (plant_id, person_id),
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row else None

    async def erase_phone(self, plant_id: str, person_id: str) -> None:
        await self._db.execute(
            "DELETE FROM contacts WHERE plant_id = ? AND person_id = ?", (plant_id, person_id)
        )
        await self._db.commit()


@asynccontextmanager
async def open_store(path: Path | str, clock: Clock = utc_now) -> AsyncGenerator[Store]:
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = await aiosqlite.connect(str(path), isolation_level=None)
    try:
        await db.execute("PRAGMA journal_mode=WAL")
        await db.execute("PRAGMA busy_timeout=5000")
        await db.executescript(SCHEMA)
        yield Store(db, clock)
    finally:
        await db.close()
