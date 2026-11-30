"""The escalation engine's tick: run every few seconds, for every plant.

Each tick re-derives what is due from the log (views/ladder.py), so it holds no timers and a
restart loses nothing. A call is written to the log *before* it is dialled; a second
scheduler, or a retry after a crash, sees it and does not dial again. Several unacknowledged
notes for the same person become one call that names them all.
"""

import logging
from collections import defaultdict
from dataclasses import dataclass

from paali.domain.events import (
    EscalationCallOutcome,
    EscalationCallPlaced,
    EscalationExhausted,
)
from paali.domain.model import new_id
from paali.escalation.dialer import Dials
from paali.log.plantlog import PlantLog
from paali.views.ladder import Breach, DueCall, due_calls, stale_calls, watchdog

logger = logging.getLogger(__name__)

ACTOR = "system:escalation"


@dataclass(frozen=True)
class TickResult:
    placed: list[str]
    exhausted: list[tuple[str, str]]
    breaches: list[Breach]


async def tick(log: PlantLog, dialer: Dials, channel: str) -> TickResult:
    await log.refresh()
    if log.state.config is None:
        return TickResult([], [], [])
    now = log.now()

    for call in stale_calls(log.state, now):
        await log.record(
            EscalationCallOutcome(call_id=call.call_id, outcome="no_answer", detail="timed out"),
            actor=ACTOR,
        )

    due, spent = due_calls(log.state, now)
    for issue_id, shift_id in spent:
        await log.record(EscalationExhausted(issue_id=issue_id, shift_id=shift_id), actor=ACTOR)
        logger.error("escalation_exhausted issue=%s shift=%s", issue_id, shift_id)

    groups: dict[tuple[str, str, int, int], list[DueCall]] = defaultdict(list)
    for item in due:
        groups[(item.person_id, item.shift_id, item.rung, item.attempt)].append(item)

    placed: list[str] = []
    for (person_id, shift_id, rung, attempt), items in groups.items():
        call_id = new_id("c")
        await log.record(
            EscalationCallPlaced(
                call_id=call_id,
                issue_ids=tuple(i.issue_id for i in items),
                shift_id=shift_id,
                rung=rung,
                attempt=attempt,
                person_id=person_id,
                channel="sip" if channel == "sip" else "browser",
            ),
            actor=ACTOR,
        )
        placed.append(call_id)
        try:
            await dialer.dial(log, call_id)
        except Exception as error:
            logger.exception("dial_failed")
            await log.record(
                EscalationCallOutcome(
                    call_id=call_id, outcome="failed", detail=type(error).__name__
                ),
                actor=ACTOR,
            )

    breaches = watchdog(log.state, now)
    for breach in breaches:
        logger.error("watchdog_breach issue=%s shift=%s: %s", *breach.__dict__.values())
    return TickResult(placed, spent, breaches)
