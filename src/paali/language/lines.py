"""Everything Paali can say, as one interface each language implements.

This is the whole spoken vocabulary of the product. Every sentence is written here by code
from stored data; no model writes a line. Numbers, quantities, times and dates are marked
(marks.py) so the voice says them in words and screens show digits.

How Paali talks: like a capable colleague on the floor, not a form. It greets people by name,
says back the gist of what it heard before asking anything, reads back only what was said, in
the floor's own words ("सेफ्टी", "कन्फर्म", "மெஷின்"), and keeps every turn short.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from paali.domain.model import (
    NONE_SAID,
    Hazard,
    Language,
    Limit,
    LimitParameter,
    MachineState,
    NoteClass,
)


@dataclass(frozen=True)
class NoteView:
    """A note with every free-text phrase already in the listener's language."""

    machine_number: int
    machine_name: str
    problem: str | None
    action: str | None
    state: MachineState | None
    pending: str | None
    limit: Limit | None
    hazards: tuple[Hazard, ...]
    note_class: NoteClass
    who: str
    at: datetime
    tz: str


@dataclass(frozen=True)
class PastIssue:
    """One earlier issue on a machine, for a machine-memory answer."""

    opened_at: datetime
    who: str
    problem: str
    action: str | None
    closed_at: datetime | None
    how_closed: str | None
    tz: str


Field = str  # "problem" | "action" | "state" | "pending" | "limit"


def said(value: str | None) -> bool:
    """A phrase the speaker actually gave (not missing, not "nothing")."""
    return value is not None and value != NONE_SAID


def first_name(name: str) -> str:
    return name.split()[0] if name.strip() else name


class Lines(ABC):
    language: Language

    # --- shared pieces ------------------------------------------------------

    @abstractmethod
    def machine(self, number: int, name: str) -> str: ...

    @abstractmethod
    def state(self, state: MachineState) -> str: ...

    @abstractmethod
    def limit(self, limit: Limit) -> str:
        """Descriptive: "speed not above 60%"."""

    @abstractmethod
    def limit_instruction(self, limit: Limit) -> str:
        """Imperative, for the incoming shift: "don't run the speed above 60%"."""

    @abstractmethod
    def note_class(self, note_class: NoteClass) -> str: ...

    @abstractmethod
    def hazard(self, hazard: Hazard) -> str: ...

    @abstractmethod
    def none_said(self) -> str: ...

    @abstractmethod
    def not_said(self) -> str: ...

    @abstractmethod
    def field_label(self, field: Field) -> str: ...

    def phrase(self, value: str | None) -> str:
        if value is None:
            return self.not_said()
        return self.none_said() if value == NONE_SAID else value

    # --- handover (outgoing operator) ---------------------------------------

    @abstractmethod
    def open_issues_intro(self, number: int, name: str, count: int, who: str) -> str: ...

    @abstractmethod
    def issue_summary(self, view: NoteView) -> str: ...

    @abstractmethod
    def ask_issue_update(self) -> str: ...

    @abstractmethod
    def carried_forward(self) -> str: ...

    @abstractmethod
    def resolved(self, needs_signoff: bool) -> str: ...

    @abstractmethod
    def ask_report(self, number: int, name: str, first: bool, who: str = "") -> str: ...

    @abstractmethod
    def heard_problem(self, problem: str) -> str:
        """The gist said back before a follow-up question: "अच्छा, बेयरिंग गरम है।"."""

    @abstractmethod
    def go_ahead(self) -> str: ...

    @abstractmethod
    def ask_field(self, field: Field, limit_parameter: LimitParameter | None = None) -> str: ...

    @abstractmethod
    def readback(self, view: NoteView) -> str:
        """What will be saved, in one or two plain sentences, only what was said."""

    @abstractmethod
    def ask_what_is_wrong(self) -> str: ...

    @abstractmethod
    def saved(self) -> str: ...

    @abstractmethod
    def saved_for_review(self) -> str: ...

    @abstractmethod
    def nothing_to_report(self) -> str: ...

    @abstractmethod
    def handover_done(self) -> str: ...

    @abstractmethod
    def off_topic(self) -> str:
        """Something Paali can't use: say what it is for, and how to finish."""

    @abstractmethod
    def no_advice(self) -> str:
        """Asked how to repair something: Paali never advises; it names who to ask."""

    # --- briefing (incoming operator) ---------------------------------------

    @abstractmethod
    def brief_intro(
        self, number: int, name: str, safety: int, other: int, who: str = ""
    ) -> str: ...

    @abstractmethod
    def note_text(self, view: NoteView) -> str:
        """The note as the incoming shift hears it; also the stored rendering."""

    @abstractmethod
    def ask_ack(self) -> str: ...

    @abstractmethod
    def ask_teach_back(self, limit: Limit) -> str: ...

    @abstractmethod
    def say_the_number(self, limit: Limit) -> str:
        """After a plain "yes" to a teach-back: just the number, please."""

    @abstractmethod
    def acknowledged(self) -> str: ...

    @abstractmethod
    def teach_back_wrong(self, limit: Limit) -> str: ...

    @abstractmethod
    def teach_back_failed(self) -> str: ...

    @abstractmethod
    def other_notes(self, count: int) -> str: ...

    @abstractmethod
    def translation_unchecked(self) -> str: ...

    @abstractmethod
    def playing_original(self) -> str: ...

    @abstractmethod
    def brief_done(self) -> str: ...

    @abstractmethod
    def briefing_giving_up(self) -> str: ...

    # --- escalation call (supervisor, plant head) ---------------------------

    @abstractmethod
    def call_intro(self, plant: str) -> str:
        """Who is calling, and that it is an automated safety call."""

    @abstractmethod
    def call_item(self, view: NoteView, shift_name: str) -> str: ...

    @abstractmethod
    def call_ask(self) -> str: ...

    @abstractmethod
    def call_taken(self) -> str:
        """Thanks, what happens now, and what to do next."""

    @abstractmethod
    def call_declined(self) -> str: ...

    @abstractmethod
    def call_unclear(self) -> str: ...

    @abstractmethod
    def call_already_handled(self) -> str: ...

    @abstractmethod
    def call_goodbye_unclear(self) -> str: ...

    # --- machine memory -----------------------------------------------------

    @abstractmethod
    def memory_none(self) -> str: ...

    @abstractmethod
    def memory_answer(self, past: list[PastIssue]) -> str: ...

    # --- turn mechanics -----------------------------------------------------

    @abstractmethod
    def not_heard(self) -> str: ...

    @abstractmethod
    def say_yes_or_no(self) -> str: ...

    @abstractmethod
    def giving_up(self) -> str: ...

    @abstractmethod
    def busy_elsewhere(self) -> str: ...
