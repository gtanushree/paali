import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from paali.domain.events import DemoClockSet, LineRegistered
from paali.log.audio import AudioStore
from paali.log.chain import GENESIS, first_broken
from paali.log.store import Store

AT = datetime(2026, 12, 1, 0, 30, tzinfo=UTC)


async def test_events_chain_per_plant(store: Store) -> None:
    a1 = await store.append("pl_a", LineRegistered(line_id="A", name="Dyeing"), "admin", AT)
    b1 = await store.append("pl_b", LineRegistered(line_id="A", name="Weaving"), "admin", AT)
    a2 = await store.append("pl_a", DemoClockSet(offset_seconds=60), "system", AT)
    assert a1.prev_hash == GENESIS
    assert b1.prev_hash == GENESIS  # each plant has its own chain
    assert a2.prev_hash == a1.hash
    assert await store.verify("pl_a") is None
    assert [e.seq for e in await store.events("pl_a")] == [a1.seq, a2.seq]
    assert await store.events("pl_a", after_seq=a1.seq) == [a2]


async def test_events_cannot_be_updated_or_deleted(store: Store) -> None:
    await store.append("pl_a", LineRegistered(line_id="A", name="Dyeing"), "admin", AT)
    db = store._db  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        await db.execute("UPDATE events SET actor = 'someone else'")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        await db.execute("DELETE FROM events")


async def test_a_changed_payload_breaks_the_chain(store: Store) -> None:
    for name in ("Dyeing", "Finishing", "Packing"):
        await store.append("pl_a", LineRegistered(line_id=name[0], name=name), "admin", AT)
    events = await store.events("pl_a")
    tampered = [
        events[0],
        events[1].model_copy(update={"payload": {"line_id": "F", "name": "Edited"}}),
        events[2],
    ]
    assert first_broken(tampered) == events[1].seq


async def test_contacts_are_kept_outside_the_log_and_erasable(store: Store) -> None:
    await store.set_phone("pl_a", "p_1", "+919800000001")
    assert await store.phone("pl_a", "p_1") == "+919800000001"
    await store.erase_phone("pl_a", "p_1")
    assert await store.phone("pl_a", "p_1") is None


def test_audio_is_content_addressed(tmp_path: Path) -> None:
    audio = AudioStore(tmp_path)
    digest = audio.put(b"RIFF-fake-wav")
    assert audio.put(b"RIFF-fake-wav") == digest
    assert audio.get(digest) == b"RIFF-fake-wav"
    with pytest.raises(ValueError, match="not an audio hash"):
        audio.get("../../etc/passwd")
