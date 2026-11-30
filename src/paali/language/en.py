"""English lines: the supervisor's default, the console's language, and the judges' option."""

from paali.domain.model import (
    Hazard,
    Language,
    Limit,
    LimitParameter,
    MachineState,
    NoteClass,
)
from paali.language.lines import Field, Lines, NoteView, PastIssue, first_name, said
from paali.language.marks import d, n, q, t

_PARAM = {
    LimitParameter.SPEED: "speed",
    LimitParameter.TEMPERATURE: "temperature",
    LimitParameter.PRESSURE: "pressure",
    LimitParameter.LOAD: "load",
    LimitParameter.OTHER: "limit",
}
_STATE = {
    MachineState.RUNNING: "running",
    MachineState.RUNNING_RESTRICTED: "running with a limit",
    MachineState.STOPPED: "stopped",
    MachineState.LOCKED_OUT: "locked out",
}
_HAZARD = {
    Hazard.GUARD_BYPASSED: "guard removed",
    Hazard.INTERLOCK_BYPASSED: "interlock not working",
    Hazard.LEAK: "leak",
    Hazard.OVERHEATING: "overheating",
    Hazard.ELECTRICAL: "electrical fault",
    Hazard.TEMPORARY_FIX: "temporary fix",
    Hazard.MAINTENANCE_IN_PROGRESS: "maintenance in progress",
    Hazard.PERMIT_OPEN: "permit open",
    Hazard.ABNORMAL_NOISE: "abnormal noise",
    Hazard.VIBRATION: "vibration",
    Hazard.FIRE_RISK: "fire risk",
    Hazard.OTHER: "other hazard",
}
_LABEL = {
    "problem": "Problem",
    "action": "Action taken",
    "state": "State",
    "pending": "Pending",
    "limit": "Limit",
}


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _hello(who: str) -> str:
    return f"Hi {first_name(who)}!" if who else "Hi!"


class English(Lines):
    language = Language.ENGLISH

    def machine(self, number: int, name: str) -> str:
        return f"machine {n(number)}, the {name.lower()}"

    def state(self, state: MachineState) -> str:
        return _STATE[state]

    def limit(self, limit: Limit) -> str:
        side = "not above" if limit.bound == "max" else "not below"
        return f"{_PARAM[limit.parameter]} {side} {q(limit.value, limit.unit)}"

    def limit_instruction(self, limit: Limit) -> str:
        side = "above" if limit.bound == "max" else "below"
        return f"Don't run the {_PARAM[limit.parameter]} {side} {q(limit.value, limit.unit)}"

    def note_class(self, note_class: NoteClass) -> str:
        return {
            NoteClass.SAFETY_CRITICAL: "This goes in as a safety note",
            NoteClass.PENDING: "This goes in as pending work",
            NoteClass.INFO: "This is for information",
        }[note_class]

    def hazard(self, hazard: Hazard) -> str:
        return _HAZARD[hazard]

    def none_said(self) -> str:
        return "nothing"

    def not_said(self) -> str:
        return "not said"

    def field_label(self, field: Field) -> str:
        return _LABEL[field]

    # --- handover ---------------------------------------------------------------

    def open_issues_intro(self, number: int, name: str, count: int, who: str) -> str:
        noun = "one open issue" if count == 1 else f"{n(count)} open issues"
        return f"{_hello(who)} {_cap(self.machine(number, name))} has {noun}."

    def issue_summary(self, view: NoteView) -> str:
        line = f"Since {d(view.at, view.tz)}: {self.phrase(view.problem)}"
        if view.limit:
            line += f", {self.limit(view.limit)}"
        return f"{line}."

    def ask_issue_update(self) -> str:
        return "Is it still the same, has something changed, or is it fixed?"

    def carried_forward(self) -> str:
        return "Okay, I'll tell the next shift again."

    def resolved(self, needs_signoff: bool) -> str:
        if needs_signoff:
            return "Great, fixed! Noted. A supervisor will confirm it."
        return "Great, noted."

    def ask_report(self, number: int, name: str, first: bool, who: str = "") -> str:
        if first:
            return f"{_hello(who)} {_cap(self.machine(number, name))}. What should the next shift know?"
        return "Anything else?"

    def heard_problem(self, problem: str) -> str:
        return f"Okay, {problem}."

    def go_ahead(self) -> str:
        return "Sure, go ahead."

    def ask_field(self, field: Field, limit_parameter: LimitParameter | None = None) -> str:
        match field:
            case "problem":
                return "What's the problem?"
            case "action":
                return "What have you done about it so far?"
            case "state":
                return "Is the machine running now, or stopped?"
            case "pending":
                return "And what still needs to be done?"
            case _:
                if limit_parameter in (None, LimitParameter.OTHER):
                    return "What's the limit? Just say the number."
                return f"Up to what {_PARAM[limit_parameter]}? Just say the number."

    def readback(self, view: NoteView) -> str:
        parts = [f"So I've got: {self.phrase(view.problem)}."]
        if said(view.action):
            parts.append(f"{_cap(view.action or '')}.")
        elif view.action is not None:
            parts.append("Nothing done yet.")
        if view.state is not None and view.state in (MachineState.STOPPED, MachineState.LOCKED_OUT):
            parts.append(f"Machine {_STATE[view.state]}.")
        if view.limit:
            parts.append(f"{_cap(self.limit(view.limit))}.")
        if said(view.pending):
            parts.append(f"Still to do: {view.pending}.")
        elif view.pending is not None:
            parts.append("Nothing pending.")
        if view.note_class == NoteClass.SAFETY_CRITICAL:
            parts.append("This goes in as a safety note.")
        parts.append("Is that right?")
        return " ".join(parts)

    def ask_what_is_wrong(self) -> str:
        return "No problem. What should I change?"

    def saved(self) -> str:
        return "Great, saved."

    def saved_for_review(self) -> str:
        return "Saved as I heard it. A supervisor will take a look."

    def nothing_to_report(self) -> str:
        return "Okay, noted that there's nothing to hand over on this machine. Thanks!"

    def handover_done(self) -> str:
        return "Done! The next shift will hear it in their language. Thanks!"

    def off_topic(self) -> str:
        return "I only take handovers for this machine. Tell me about the machine, or say 'that's all'."

    def no_advice(self) -> str:
        return "I can't give repair advice. Please check with maintenance or your supervisor."

    # --- briefing ---------------------------------------------------------------

    def brief_intro(self, number: int, name: str, safety: int, other: int, who: str = "") -> str:
        head = f"{_hello(who)} {_cap(self.machine(number, name))}."
        if safety == 0 and other == 0:
            return f"{head} No open issues."
        if safety == 0:
            return f"{head} {_cap(n(other))} notes for you."
        noun = "one safety note" if safety == 1 else f"{n(safety)} safety notes"
        return f"{head} There's {noun}." if safety == 1 else f"{head} There are {noun}."

    def note_text(self, view: NoteView) -> str:
        parts = [f"{_cap(self.phrase(view.problem))}."]
        if said(view.action):
            parts.append(f"{_cap(view.action or '')}.")
        if view.state is not None and view.state in (MachineState.STOPPED, MachineState.LOCKED_OUT):
            parts.append(f"Machine {_STATE[view.state]}.")
        if view.limit:
            parts.append(f"{self.limit_instruction(view.limit)}.")
        if said(view.pending):
            parts.append(f"Still to do: {view.pending}.")
        parts.append(f"From {view.who}, at {t(view.at, view.tz)}.")
        return " ".join(parts)

    def ask_ack(self) -> str:
        return "Got it? Just say yes."

    def ask_teach_back(self, limit: Limit) -> str:
        return f"Got it? So, up to what {_PARAM[limit.parameter]}?"

    def say_the_number(self, limit: Limit) -> str:
        return f"Just say the number: up to what {_PARAM[limit.parameter]}?"

    def acknowledged(self) -> str:
        return "Noted. Just remember, hearing this doesn't make the machine safe."

    def teach_back_wrong(self, limit: Limit) -> str:
        return f"Not quite: the {_PARAM[limit.parameter]} limit is {q(limit.value, limit.unit)}. Once more, up to what?"

    def teach_back_failed(self) -> str:
        return "No problem, a supervisor will go over it with you."

    def other_notes(self, count: int) -> str:
        return "Other notes:" if count > 1 else "One more note:"

    def translation_unchecked(self) -> str:
        return "I'm not certain of this translation. Say 'original' to hear the recording."

    def playing_original(self) -> str:
        return "Here's the original recording."

    def brief_done(self) -> str:
        return "That's all. Work safe!"

    def briefing_giving_up(self) -> str:
        return "I can't hear clearly right now. Please scan the tag again in a bit."

    # --- escalation call --------------------------------------------------------

    def call_intro(self, plant: str) -> str:
        return f"Hello, this is Paali from {plant}. This is an automated safety call."

    def call_item(self, view: NoteView, shift_name: str) -> str:
        parts = [
            f"{_cap(self.machine(view.machine_number, view.machine_name))} has a safety note that "
            f"shift {shift_name} hasn't heard yet.",
            f"{_cap(self.phrase(view.problem))}.",
        ]
        if view.limit:
            parts.append(f"{_cap(self.limit(view.limit))}.")
        parts.append(f"{view.who} logged it at {t(view.at, view.tz)}.")
        return " ".join(parts)

    def call_ask(self) -> str:
        return "Will you take this? Please say yes or no, or say 'repeat' to hear it again."

    def call_taken(self) -> str:
        return (
            "Thank you. It's in your name now, and no one else will be called. "
            "Please go to the machine and brief the operator."
        )

    def call_declined(self) -> str:
        return "Okay. I'll call the next person."

    def call_unclear(self) -> str:
        return "Sorry, I didn't catch that. Will you take this? Yes or no."

    def call_already_handled(self) -> str:
        return (
            "Good news: this note has been heard in the meantime. Nothing more is needed. Thanks!"
        )

    def call_goodbye_unclear(self) -> str:
        return "No problem, I'll call back shortly."

    # --- machine memory ---------------------------------------------------------

    def memory_none(self) -> str:
        return "There's nothing like that in this machine's records."

    def memory_answer(self, past: list[PastIssue]) -> str:
        parts: list[str] = []
        for index, item in enumerate(past):
            lead = "Last time" if index == 0 else "Before that"
            parts.append(
                f"{lead}, on {d(item.opened_at, item.tz)}, {item.who} reported: {item.problem}."
            )
            if item.action:
                parts.append(f"What was done: {item.action}.")
            if item.closed_at and item.how_closed:
                parts.append(f"Fixed on {d(item.closed_at, item.tz)}: {item.how_closed}.")
            elif item.closed_at:
                parts.append(f"Closed on {d(item.closed_at, item.tz)}.")
            else:
                parts.append("It's still open.")
        return " ".join(parts)

    # --- turn mechanics ---------------------------------------------------------

    def not_heard(self) -> str:
        return "Sorry, I didn't hear that. Hold the phone close and speak."

    def say_yes_or_no(self) -> str:
        return "Just yes or no, please."

    def giving_up(self) -> str:
        return "I can't hear clearly right now. I've kept what I heard for the supervisor."

    def busy_elsewhere(self) -> str:
        return "Someone else is handing over this machine right now. Please try again shortly."
