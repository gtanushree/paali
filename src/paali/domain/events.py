"""Every fact Paali records, as a typed event.

The log stores `(type, payload)`; this module is the only place that knows the payload of
each type. Events are never edited: a correction, a review, a closure is a new event.
Phone numbers are not in the log. They live in the contacts table, which can be erased; the
log holds only a hash, so erasing a number never breaks the chain.
"""

from datetime import datetime
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict

from paali.domain.model import (
    Language,
    MachineState,
    NoteClass,
    NoteFields,
    Phrase,
    Role,
    Rung,
    ShiftDef,
)


class DomainEvent(BaseModel):
    model_config = ConfigDict(frozen=True)

    type: ClassVar[str]

    def stream(self) -> str:
        return "plant"


class PlantConfigured(DomainEvent):
    type: ClassVar[str] = "plant.configured"
    name: str
    city: str
    timezone: str = "Asia/Kolkata"
    shifts: tuple[ShiftDef, ...]
    ack_window_minutes: int = 15
    handover_window_minutes: int = 30
    ladder: tuple[Rung, ...]
    teach_back: bool = True
    sandbox: bool = False


class LineRegistered(DomainEvent):
    type: ClassVar[str] = "line.registered"
    line_id: str
    name: str


class MachineRegistered(DomainEvent):
    type: ClassVar[str] = "machine.registered"
    machine_id: str
    line_id: str
    number: int
    name: dict[Language, str]
    tag: str

    def stream(self) -> str:
        return f"machine:{self.machine_id}"


class PersonEnrolled(DomainEvent):
    type: ClassVar[str] = "person.enrolled"
    person_id: str
    name: str
    role: Role
    language: Language
    shifts: tuple[str, ...] = ()
    lines: tuple[str, ...] = ()
    phone_hash: str | None = None

    def stream(self) -> str:
        return f"person:{self.person_id}"


class PersonNotified(DomainEvent):
    """The person heard or read the recording notice, in their language."""

    type: ClassVar[str] = "person.notified"
    person_id: str
    notice_version: str
    language: Language
    channel: Literal["voice", "screen", "paper"]

    def stream(self) -> str:
        return f"person:{self.person_id}"


class DemoClockSet(DomainEvent):
    """Sandbox plants only: the plant clock runs this far ahead of real time."""

    type: ClassVar[str] = "demo.clock_set"
    offset_seconds: int


class SessionStarted(DomainEvent):
    type: ClassVar[str] = "session.started"
    session_id: str
    flow: Literal["handover", "briefing"]
    machine_id: str
    person_id: str
    language: Language
    channel: Literal["web", "box", "simulator"]

    def stream(self) -> str:
        return f"machine:{self.machine_id}"


class UtteranceHeard(DomainEvent):
    type: ClassVar[str] = "utterance.heard"
    session_id: str
    machine_id: str | None
    speaker: str
    text: str
    audio_hash: str | None = None
    stt_model: str | None = None

    def stream(self) -> str:
        return f"session:{self.session_id}"


class NothingToReport(DomainEvent):
    type: ClassVar[str] = "handover.nothing_to_report"
    session_id: str
    machine_id: str
    person_id: str

    def stream(self) -> str:
        return f"machine:{self.machine_id}"


class HandoverAbandoned(DomainEvent):
    type: ClassVar[str] = "handover.abandoned"
    session_id: str
    machine_id: str
    person_id: str
    reason: str
    draft: NoteFields | None = None
    transcript: tuple[str, ...] = ()

    def stream(self) -> str:
        return f"machine:{self.machine_id}"


class IssueOpened(DomainEvent):
    type: ClassVar[str] = "issue.opened"
    issue_id: str
    machine_id: str
    note_id: str

    def stream(self) -> str:
        return f"machine:{self.machine_id}"


class NoteRecorded(DomainEvent):
    """A note the speaker confirmed at read-back (or that ran out of corrections)."""

    type: ClassVar[str] = "note.recorded"
    note_id: str
    issue_id: str
    machine_id: str
    person_id: str
    session_id: str
    language: Language
    fields: NoteFields
    note_class: NoteClass
    class_reasons: tuple[str, ...]
    readback: str
    corrections: int
    confirmed: bool
    transcript: tuple[str, ...]
    audio: tuple[str, ...] = ()  # hashes of the operator's recordings behind this note

    def stream(self) -> str:
        return f"issue:{self.issue_id}"


class NoteRendered(DomainEvent):
    type: ClassVar[str] = "note.rendered"
    note_id: str
    issue_id: str
    language: Language
    text: str
    method: Literal["source", "template", "template+translate"]
    # The free-text phrases in this language ("problem", "action", "pending"); "none" kept.
    phrases: dict[str, str] = {}
    glossary_ok: bool
    problems: tuple[str, ...] = ()

    def stream(self) -> str:
        return f"issue:{self.issue_id}"


class NoteReviewed(DomainEvent):
    type: ClassVar[str] = "note.reviewed"
    note_id: str
    issue_id: str
    # None: the note's fields were checked. A language: that rendering was checked.
    language: Language | None = None
    reviewer: str
    verdict: Literal["verified", "needs_review"]
    problems: tuple[str, ...]
    summary: str

    def stream(self) -> str:
        return f"issue:{self.issue_id}"


class NoteReclassified(DomainEvent):
    type: ClassVar[str] = "note.reclassified"
    note_id: str
    issue_id: str
    from_class: NoteClass
    to_class: NoteClass
    by: str
    reason: str

    def stream(self) -> str:
        return f"issue:{self.issue_id}"


class IssueCarriedForward(DomainEvent):
    type: ClassVar[str] = "issue.carried_forward"
    issue_id: str
    machine_id: str
    person_id: str
    session_id: str

    def stream(self) -> str:
        return f"issue:{self.issue_id}"


class IssueResolved(DomainEvent):
    """An operator says it is fixed. A safety issue then waits for a supervisor's sign-off."""

    type: ClassVar[str] = "issue.resolved"
    issue_id: str
    machine_id: str
    person_id: str
    how: Phrase | None = None
    state: MachineState | None = None
    needs_signoff: bool

    def stream(self) -> str:
        return f"issue:{self.issue_id}"


class IssueClosed(DomainEvent):
    type: ClassVar[str] = "issue.closed"
    issue_id: str
    machine_id: str
    by: str
    note: str

    def stream(self) -> str:
        return f"issue:{self.issue_id}"


class IssueAcknowledged(DomainEvent):
    """The incoming shift heard this issue. Not a statement that the machine is safe."""

    type: ClassVar[str] = "issue.acknowledged"
    issue_id: str
    shift_id: str
    note_id: str
    person_id: str
    method: Literal["teach_back", "voice", "console"]
    heard: str
    by: str | None = None  # the supervisor, for an acknowledgement given on someone's behalf

    def stream(self) -> str:
        return f"issue:{self.issue_id}"


class EscalationCallPlaced(DomainEvent):
    """Written before dialling, so a second scheduler sees it and does not dial again."""

    type: ClassVar[str] = "escalation.call_placed"
    call_id: str
    issue_ids: tuple[str, ...]
    shift_id: str
    rung: int
    attempt: int
    person_id: str
    channel: Literal["sip", "browser"]

    def stream(self) -> str:
        return f"call:{self.call_id}"


class EscalationCallOutcome(DomainEvent):
    type: ClassVar[str] = "escalation.call_outcome"
    call_id: str
    outcome: Literal["answered", "no_answer", "busy", "failed", "refused_by_policy"]
    detail: str = ""

    def stream(self) -> str:
        return f"call:{self.call_id}"


class EscalationTaken(DomainEvent):
    type: ClassVar[str] = "escalation.taken"
    issue_id: str
    shift_id: str
    person_id: str
    call_id: str | None
    heard: str

    def stream(self) -> str:
        return f"issue:{self.issue_id}"


class EscalationDeclined(DomainEvent):
    type: ClassVar[str] = "escalation.declined"
    issue_id: str
    shift_id: str
    person_id: str
    call_id: str
    heard: str

    def stream(self) -> str:
        return f"issue:{self.issue_id}"


class EscalationExhausted(DomainEvent):
    type: ClassVar[str] = "escalation.exhausted"
    issue_id: str
    shift_id: str

    def stream(self) -> str:
        return f"issue:{self.issue_id}"


class MemoryAsked(DomainEvent):
    type: ClassVar[str] = "memory.asked"
    session_id: str
    machine_id: str
    person_id: str
    question: str
    matched_issue_ids: tuple[str, ...]
    answer: str

    def stream(self) -> str:
        return f"machine:{self.machine_id}"


EVENT_TYPES: dict[str, type[DomainEvent]] = {
    cls.type: cls
    for cls in (
        PlantConfigured,
        LineRegistered,
        MachineRegistered,
        PersonEnrolled,
        PersonNotified,
        DemoClockSet,
        SessionStarted,
        UtteranceHeard,
        NothingToReport,
        HandoverAbandoned,
        IssueOpened,
        NoteRecorded,
        NoteRendered,
        NoteReviewed,
        NoteReclassified,
        IssueCarriedForward,
        IssueResolved,
        IssueClosed,
        IssueAcknowledged,
        EscalationCallPlaced,
        EscalationCallOutcome,
        EscalationTaken,
        EscalationDeclined,
        EscalationExhausted,
        MemoryAsked,
    )
}


class Event(BaseModel):
    """One stored row of the log: a domain event plus where and when it was written."""

    model_config = ConfigDict(frozen=True)

    seq: int
    plant_id: str
    stream: str
    type: str
    payload: dict[str, Any]
    actor: str
    at: datetime
    prev_hash: str
    hash: str

    def body(self) -> DomainEvent:
        return EVENT_TYPES[self.type].model_validate(self.payload)
