"""The per-plant hash chain that makes the record tamper-evident.

Each event's hash covers the previous event's hash in the same plant, so changing or deleting
any past event breaks every hash after it. Canonical JSON keeps the hash stable.
"""

import hashlib
import json
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from paali.domain.events import Event

GENESIS = "0" * 64


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def event_hash(
    prev: str,
    plant_id: str,
    stream: str,
    event_type: str,
    payload: dict[str, Any],
    actor: str,
    at: datetime,
) -> str:
    body = canonical(
        {
            "prev": prev,
            "plant": plant_id,
            "stream": stream,
            "type": event_type,
            "payload": payload,
            "actor": actor,
            "at": at.isoformat(),
        }
    )
    return hashlib.sha256(body.encode()).hexdigest()


def first_broken(events: Iterable[Event]) -> int | None:
    """The seq of the first event whose hash does not hold, or None if the chain is intact."""
    prev = GENESIS
    for e in events:
        expected = event_hash(prev, e.plant_id, e.stream, e.type, e.payload, e.actor, e.at)
        if e.prev_hash != prev or e.hash != expected:
            return e.seq
        prev = e.hash
    return None
