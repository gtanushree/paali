"""The plan's measures (§8), computed from the log for a period. Nothing is stored or estimated."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from paali.domain.model import NoteClass
from paali.views import shifts
from paali.views.plant import Issue, PlantState


@dataclass(frozen=True)
class Measures:
    safety_notes_due: int
    acknowledged_in_window: int
    never_acknowledged_never_escalated: int
    escalated: int
    median_handover_seconds: float | None
    readback_corrections: int
    notes_saved: int
    abandoned_handovers: int
    repeat_faults_7d: int
    median_hours_to_close: float | None


def _open_at(issue: Issue, moment: datetime) -> bool:
    if issue.opened_at >= moment:
        return False
    ended = issue.resolved_at or issue.closed_at
    return ended is None or ended > moment


def measures(state: PlantState, start: datetime, end: datetime) -> Measures:
    plant = state.plant
    window = timedelta(minutes=plant.ack_window_minutes)
    due = in_window = silent = escalated = 0
    for shift in shifts.instances(plant.shifts, plant.timezone, end, days=(end - start).days + 1):
        deadline = shift.starts_at + window
        if not (start <= shift.starts_at and deadline <= end):
            continue
        for issue in state.issues.values():
            if issue.note_class != NoteClass.SAFETY_CRITICAL or not _open_at(
                issue, shift.starts_at
            ):
                continue
            due += 1
            ack = state.acks.get((issue.issue_id, shift.id))
            called = any(
                issue.issue_id in c.issue_ids and c.shift_id == shift.id
                for c in state.calls.values()
            )
            escalated += called
            if ack and ack[1] <= deadline:
                in_window += 1
            elif not ack and not called and (issue.issue_id, shift.id) not in state.taken:
                silent += 1

    durations = [
        (s.last_at - s.started_at).total_seconds()
        for s in state.sessions.values()
        if s.flow == "handover" and start <= s.started_at < end and s.last_at > s.started_at
    ]
    notes = [n for n in state.notes.values() if start <= n.at < end]
    closed = [
        (i.closed_at - i.opened_at).total_seconds() / 3600
        for i in state.issues.values()
        if i.closed_at and start <= i.closed_at < end
    ]
    return Measures(
        safety_notes_due=due,
        acknowledged_in_window=in_window,
        never_acknowledged_never_escalated=silent,
        escalated=escalated,
        median_handover_seconds=median(durations) if durations else None,
        readback_corrections=sum(1 for n in notes if n.corrections),
        notes_saved=len(notes),
        abandoned_handovers=sum(1 for _, at in state.abandoned if start <= at < end),
        repeat_faults_7d=_repeats(state, start, end),
        median_hours_to_close=median(closed) if closed else None,
    )


def _repeats(state: PlantState, start: datetime, end: datetime) -> int:
    """Issues opened on a machine within 7 days of an earlier issue there sharing a hazard."""
    count = 0
    by_machine: dict[str, list[Issue]] = {}
    for issue in sorted(state.issues.values(), key=lambda i: i.opened_at):
        if not issue.note_ids:
            continue
        hazards = set(state.first_note(issue).fields.hazards)
        earlier = by_machine.setdefault(issue.machine_id, [])
        if start <= issue.opened_at < end and any(
            hazards & set(state.first_note(e).fields.hazards)
            and timedelta(0) <= issue.opened_at - (e.closed_at or e.opened_at) <= timedelta(days=7)
            for e in earlier
        ):
            count += 1
        earlier.append(issue)
    return count
