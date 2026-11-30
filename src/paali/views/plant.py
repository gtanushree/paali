"""The plant as it stands: everything the log says, folded into one read model.

`fold(events)` is a pure function and the only way state is built. Nothing here is written
back to the log; rebuilding from the same events always gives the same state.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from paali.domain.events import (
    DemoClockSet,
    EscalationCallOutcome,
    EscalationCallPlaced,
    EscalationDeclined,
    EscalationExhausted,
    EscalationTaken,
    Event,
    HandoverAbandoned,
    IssueAcknowledged,
    IssueCarriedForward,
    IssueClosed,
    IssueOpened,
    IssueResolved,
    LineRegistered,
    MachineRegistered,
    MemoryAsked,
    NoteReclassified,
    NoteRecorded,
    NoteRendered,
    NoteReviewed,
    NothingToReport,
    PersonEnrolled,
    PersonNotified,
    PlantConfigured,
    SessionStarted,
)
from paali.domain.model import (
    Language,
    NoteClass,
    NoteFields,
    Role,
    ShiftInstance,
)
from paali.views import shifts


@dataclass
class Machine:
    machine_id: str
    line_id: str
    number: int
    name: dict[Language, str]
    tag: str

    def label(self, language: Language) -> str:
        return self.name.get(language) or self.name[Language.ENGLISH]


@dataclass
class Person:
    person_id: str
    name: str
    role: Role
    language: Language
    shifts: tuple[str, ...]
    lines: tuple[str, ...]
    notified: bool = False


@dataclass
class Rendering:
    language: Language
    text: str
    method: str
    phrases: dict[str, str]
    glossary_ok: bool
    problems: tuple[str, ...]
    review: NoteReviewed | None = None


@dataclass
class Note:
    note_id: str
    issue_id: str
    machine_id: str
    person_id: str
    session_id: str
    at: datetime
    language: Language
    fields: NoteFields
    note_class: NoteClass
    class_reasons: tuple[str, ...]
    readback: str
    corrections: int
    confirmed: bool
    transcript: tuple[str, ...]
    audio: tuple[str, ...] = ()
    renderings: dict[Language, Rendering] = field(default_factory=lambda: {})
    review: NoteReviewed | None = None


IssueStatus = Literal["open", "resolved", "closed"]


@dataclass
class Issue:
    issue_id: str
    machine_id: str
    opened_at: datetime
    note_ids: list[str]
    note_class: NoteClass = NoteClass.INFO
    status: IssueStatus = "open"
    resolved: IssueResolved | None = None
    resolved_at: datetime | None = None
    closed_at: datetime | None = None
    closed_by: str | None = None
    carried_forward: list[tuple[datetime, str]] = field(default_factory=lambda: [])

    @property
    def is_open(self) -> bool:
        """Still something the next shift must hear about. A resolution awaiting sign-off is not."""
        return self.status == "open"


@dataclass
class Call:
    call_id: str
    issue_ids: tuple[str, ...]
    shift_id: str
    rung: int
    attempt: int
    person_id: str
    channel: str
    placed_at: datetime
    outcome: str | None = None
    outcome_at: datetime | None = None


@dataclass
class Session:
    session_id: str
    flow: str
    machine_id: str
    person_id: str
    started_at: datetime
    last_at: datetime
    finished: bool = False


@dataclass
class PlantState:
    plant_id: str
    config: PlantConfigured | None = None
    clock_offset: timedelta = timedelta(0)
    lines: dict[str, LineRegistered] = field(default_factory=lambda: {})
    machines: dict[str, Machine] = field(default_factory=lambda: {})
    people: dict[str, Person] = field(default_factory=lambda: {})
    issues: dict[str, Issue] = field(default_factory=lambda: {})
    notes: dict[str, Note] = field(default_factory=lambda: {})
    calls: dict[str, Call] = field(default_factory=lambda: {})
    acks: dict[tuple[str, str], tuple[IssueAcknowledged, datetime]] = field(
        default_factory=lambda: {}
    )
    taken: dict[tuple[str, str], tuple[EscalationTaken, datetime]] = field(
        default_factory=lambda: {}
    )
    declined: dict[tuple[str, str], list[EscalationDeclined]] = field(default_factory=lambda: {})
    exhausted: set[tuple[str, str]] = field(default_factory=lambda: set())
    sessions: dict[str, Session] = field(default_factory=lambda: {})
    abandoned: list[tuple[HandoverAbandoned, datetime]] = field(default_factory=lambda: [])
    nothing_to_report: list[tuple[NothingToReport, datetime]] = field(default_factory=lambda: [])
    questions: list[tuple[MemoryAsked, datetime]] = field(default_factory=lambda: [])
    head_seq: int = 0  # the log's sequence is shared by all plants; this is the last one applied
    head_hash: str = ""
    event_count: int = 0  # events in this plant's own chain

    # --- reads -------------------------------------------------------------

    @property
    def plant(self) -> PlantConfigured:
        if self.config is None:
            raise LookupError(f"plant {self.plant_id} is not configured")
        return self.config

    def machine_by_tag(self, tag: str) -> Machine | None:
        return next((m for m in self.machines.values() if m.tag == tag), None)

    def open_issues(self, machine_id: str) -> list[Issue]:
        found = [i for i in self.issues.values() if i.machine_id == machine_id and i.is_open]
        return sorted(found, key=lambda i: (-i.note_class, i.opened_at))

    def latest_note(self, issue: Issue) -> Note:
        return self.notes[issue.note_ids[-1]]

    def first_note(self, issue: Issue) -> Note:
        return self.notes[issue.note_ids[0]]

    def current_shift(self, now: datetime) -> ShiftInstance:
        return shifts.current(self.plant.shifts, self.plant.timezone, now)

    def incoming_shift(self, now: datetime) -> ShiftInstance:
        window = timedelta(minutes=self.plant.handover_window_minutes)
        return shifts.incoming(self.plant.shifts, self.plant.timezone, now, window)

    def needs_ack(self, issue: Issue, shift: ShiftInstance) -> bool:
        """Every open safety-critical issue raised before a shift starts must be heard by it."""
        return (
            issue.is_open
            and issue.note_class == NoteClass.SAFETY_CRITICAL
            and issue.opened_at < shift.starts_at
        )

    def ack_deadline(self, shift: ShiftInstance) -> datetime:
        return shift.starts_at + timedelta(minutes=self.plant.ack_window_minutes)

    def unacknowledged(self, shift: ShiftInstance, machine_id: str | None = None) -> list[Issue]:
        return [
            i
            for i in self.issues.values()
            if (machine_id is None or i.machine_id == machine_id)
            and self.needs_ack(i, shift)
            and (i.issue_id, shift.id) not in self.acks
        ]

    def people_with(self, role: Role, shift_name: str | None = None) -> list[Person]:
        return [
            p
            for p in self.people.values()
            if p.role == role and (shift_name is None or not p.shifts or shift_name in p.shifts)
        ]


def fold(plant_id: str, events: list[Event]) -> PlantState:
    state = PlantState(plant_id=plant_id)
    for event in events:
        apply(state, event)
    return state


def apply(state: PlantState, event: Event) -> None:
    if event.seq <= state.head_seq:
        return  # already applied: folding is idempotent, so a re-read never double-counts
    body = event.body()
    at = event.at
    state.head_seq, state.head_hash = event.seq, event.hash
    state.event_count += 1
    match body:
        case PlantConfigured():
            state.config = body
        case DemoClockSet():
            state.clock_offset = timedelta(seconds=body.offset_seconds)
        case LineRegistered():
            state.lines[body.line_id] = body
        case MachineRegistered():
            state.machines[body.machine_id] = Machine(
                body.machine_id, body.line_id, body.number, dict(body.name), body.tag
            )
        case PersonEnrolled():
            state.people[body.person_id] = Person(
                body.person_id, body.name, body.role, body.language, body.shifts, body.lines
            )
        case PersonNotified():
            if person := state.people.get(body.person_id):
                person.notified = True
        case SessionStarted():
            state.sessions[body.session_id] = Session(
                body.session_id, body.flow, body.machine_id, body.person_id, at, at
            )
        case IssueOpened():
            state.issues[body.issue_id] = Issue(body.issue_id, body.machine_id, at, [])
        case NoteRecorded():
            issue = state.issues[body.issue_id]
            issue.note_ids.append(body.note_id)
            issue.note_class = max(issue.note_class, body.note_class)
            state.notes[body.note_id] = Note(
                note_id=body.note_id,
                issue_id=body.issue_id,
                machine_id=body.machine_id,
                person_id=body.person_id,
                session_id=body.session_id,
                at=at,
                language=body.language,
                fields=body.fields,
                note_class=body.note_class,
                class_reasons=body.class_reasons,
                readback=body.readback,
                corrections=body.corrections,
                confirmed=body.confirmed,
                transcript=body.transcript,
                audio=body.audio,
            )
            _touch(state, body.session_id, at)
        case NoteRendered():
            state.notes[body.note_id].renderings[body.language] = Rendering(
                body.language,
                body.text,
                body.method,
                dict(body.phrases),
                body.glossary_ok,
                body.problems,
            )
        case NoteReviewed():
            note = state.notes[body.note_id]
            if body.language is None:
                note.review = body
            elif rendering := note.renderings.get(body.language):
                rendering.review = body
        case NoteReclassified():
            note = state.notes[body.note_id]
            issue = state.issues[body.issue_id]
            note.note_class = body.to_class
            raising = body.to_class > body.from_class
            issue.note_class = max(issue.note_class, body.to_class) if raising else body.to_class
        case IssueCarriedForward():
            state.issues[body.issue_id].carried_forward.append((at, body.person_id))
            _touch(state, body.session_id, at)
        case IssueResolved():
            issue = state.issues[body.issue_id]
            issue.resolved, issue.resolved_at = body, at
            issue.status = "resolved" if body.needs_signoff else "closed"
            if not body.needs_signoff:
                issue.closed_at, issue.closed_by = at, body.person_id
        case IssueClosed():
            issue = state.issues[body.issue_id]
            issue.status, issue.closed_at, issue.closed_by = "closed", at, body.by
        case IssueAcknowledged():
            state.acks[(body.issue_id, body.shift_id)] = (body, at)
        case EscalationCallPlaced():
            state.calls[body.call_id] = Call(
                body.call_id,
                body.issue_ids,
                body.shift_id,
                body.rung,
                body.attempt,
                body.person_id,
                body.channel,
                at,
            )
        case EscalationCallOutcome():
            call = state.calls[body.call_id]
            call.outcome, call.outcome_at = body.outcome, at
        case EscalationTaken():
            state.taken[(body.issue_id, body.shift_id)] = (body, at)
        case EscalationDeclined():
            state.declined.setdefault((body.issue_id, body.shift_id), []).append(body)
        case EscalationExhausted():
            state.exhausted.add((body.issue_id, body.shift_id))
        case NothingToReport():
            state.nothing_to_report.append((body, at))
            _touch(state, body.session_id, at)
        case HandoverAbandoned():
            state.abandoned.append((body, at))
            if session := state.sessions.get(body.session_id):
                session.finished = True
        case MemoryAsked():
            state.questions.append((body, at))
        case _:
            pass


def _touch(state: PlantState, session_id: str, at: datetime) -> None:
    if session := state.sessions.get(session_id):
        session.last_at = at
