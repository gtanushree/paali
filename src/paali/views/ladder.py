"""When to call whom: the escalation ladder, derived from the log at any instant.

Nothing here holds a timer. Given the plant state and the time, these functions say which
calls are due, which calls have gone stale, and whether the core promise (every safety note
ends in an acknowledgement or an escalation) is being kept. A restart loses nothing: the same
inputs give the same answers.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from paali.domain.model import ShiftInstance
from paali.views.plant import Call, Issue, Person, PlantState

# A call with no outcome after this long is recorded as unanswered.
CALL_TIMEOUT = timedelta(minutes=2)
# How long after the acknowledgement deadline the watchdog allows before alarming.
WATCHDOG_GRACE = timedelta(minutes=2)


@dataclass(frozen=True)
class DueCall:
    issue_id: str
    shift_id: str
    rung: int
    attempt: int
    person_id: str


@dataclass(frozen=True)
class LadderStep:
    """One line of the ladder for the console: who, when, and what happened."""

    rung: int
    at: datetime
    person: Person | None
    calls: tuple[Call, ...]


def _resolved(state: PlantState, issue: Issue, shift: ShiftInstance) -> bool:
    key = (issue.issue_id, shift.id)
    return key in state.acks or key in state.taken or key in state.exhausted


def _calls(state: PlantState, issue_id: str, shift_id: str, rung: int) -> list[Call]:
    found = [
        c
        for c in state.calls.values()
        if issue_id in c.issue_ids and c.shift_id == shift_id and c.rung == rung
    ]
    return sorted(found, key=lambda c: c.attempt)


def _contact(state: PlantState, rung: int, shift: ShiftInstance) -> Person | None:
    role = state.plant.ladder[rung].role
    candidates = state.people_with(role, shift.name)
    return candidates[0] if candidates else None


def _declined_on(state: PlantState, issue_id: str, shift_id: str, calls: list[Call]) -> bool:
    ids = {c.call_id for c in calls}
    return any(d.call_id in ids for d in state.declined.get((issue_id, shift_id), []))


def next_step(
    state: PlantState, issue: Issue, shift: ShiftInstance, now: datetime
) -> DueCall | bool | None:
    """The call due now for this issue; None if nothing is due yet; True if every rung is spent."""
    for index, rung in enumerate(state.plant.ladder):
        rung_time = shift.starts_at + timedelta(minutes=rung.after_minutes)
        if now < rung_time:
            return None
        person = _contact(state, index, shift)
        if person is None:
            continue  # nobody holds this role; the watchdog flags a ladder with no one on it
        calls = _calls(state, issue.issue_id, shift.id, index)
        if _declined_on(state, issue.issue_id, shift.id, calls):
            continue
        if calls and calls[-1].outcome is None:
            return None  # a call on this rung is still ringing
        if len(calls) < rung.attempts:
            last = calls[-1] if calls else None
            due_at = (
                rung_time
                if last is None
                else (last.outcome_at or last.placed_at) + timedelta(minutes=rung.retry_minutes)
            )
            if now >= due_at:
                return DueCall(issue.issue_id, shift.id, index, len(calls) + 1, person.person_id)
            return None
    return True


def escalating(state: PlantState, now: datetime) -> list[tuple[Issue, ShiftInstance]]:
    """Issues past their acknowledgement deadline with the ladder still running."""
    shift = state.current_shift(now)
    if now < state.ack_deadline(shift):
        return []
    return [
        (issue, shift)
        for issue in state.unacknowledged(shift)
        if not _resolved(state, issue, shift)
    ]


def due_calls(state: PlantState, now: datetime) -> tuple[list[DueCall], list[tuple[str, str]]]:
    """Calls to place now, and (issue, shift) pairs whose ladder has just run out."""
    due: list[DueCall] = []
    spent: list[tuple[str, str]] = []
    for issue, shift in escalating(state, now):
        step = next_step(state, issue, shift, now)
        if step is True:
            spent.append((issue.issue_id, shift.id))
        elif isinstance(step, DueCall):
            due.append(step)
    return due, spent


def stale_calls(state: PlantState, now: datetime) -> list[Call]:
    return [
        c for c in state.calls.values() if c.outcome is None and now - c.placed_at >= CALL_TIMEOUT
    ]


def ladder(state: PlantState, issue: Issue, shift: ShiftInstance) -> list[LadderStep]:
    return [
        LadderStep(
            rung=index,
            at=shift.starts_at + timedelta(minutes=rung.after_minutes),
            person=_contact(state, index, shift),
            calls=tuple(_calls(state, issue.issue_id, shift.id, index)),
        )
        for index, rung in enumerate(state.plant.ladder)
    ]


@dataclass(frozen=True)
class Breach:
    issue_id: str
    shift_id: str
    reason: str


def watchdog(state: PlantState, now: datetime) -> list[Breach]:
    """Safety notes that are neither acknowledged nor being escalated. This must stay empty."""
    breaches: list[Breach] = []
    shift = state.current_shift(now)
    if now < state.ack_deadline(shift) + WATCHDOG_GRACE:
        return breaches
    for issue in state.unacknowledged(shift):
        key = (issue.issue_id, shift.id)
        if key in state.taken:
            continue
        if key in state.exhausted:
            breaches.append(Breach(*key, "every rung of the ladder was tried; nobody took it"))
            continue
        if not any(
            issue.issue_id in c.issue_ids and c.shift_id == shift.id for c in state.calls.values()
        ):
            breaches.append(Breach(*key, "past the deadline and no escalation call was placed"))
    return breaches
