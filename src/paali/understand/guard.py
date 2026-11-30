"""Guards: a draft keeps only what the operator actually said.

A limit whose value is not in the transcript (as digits or spoken words in the operator's
language) is dropped, and Paali asks for it instead. A phrase most of whose words the operator
never said is dropped the same way, and so is a "none" nobody said. A model can mishear or
invent a detail; it cannot get one past these checks, and the read-back catches the rest.
"""

from paali.domain.model import NONE_SAID, MachineState, NoteFields, Phrase
from paali.language.numbers import heard_numbers
from paali.language.replies import words

# Words that make an explicit "nothing" ("nothing was done", "nothing pending") believable.
NEGATIONS = frozenset(
    {
        "nahi",
        "nahin",
        "kuch",
        "नहीं",
        "नही",
        "कुछ",
        "इल्ला",
        "இல்லை",
        "இல்ல",
        "எதுவும்",
        "ஒன்னும்",
        "ஒன்றும்",
        "no",
        "nothing",
        "none",
        "nil",
    }
)


def supported(value: float, transcript: str) -> bool:
    return any(abs(value - heard) < 1e-6 for heard in heard_numbers(transcript))


def guard(fields: NoteFields, transcript: str) -> tuple[NoteFields, bool]:
    """The fields with any unsupported limit removed, and whether one was removed."""
    if fields.limit is None or supported(fields.limit.value, transcript):
        return fields, False
    return fields.model_copy(update={"limit": None}), True


def guard_none(fields: NoteFields, transcript: str) -> NoteFields:
    """A model's "none" stands only if the operator said a word of negation."""
    if any(w in NEGATIONS for w in words(transcript)):
        return fields
    update = {name: None for name in ("action", "pending") if getattr(fields, name) == NONE_SAID}
    return fields.model_copy(update=update) if update else fields


def infer_state(fields: NoteFields) -> NoteFields:
    """A limit to run under means the machine is running with a limit, unless said otherwise."""
    if fields.limit is not None and fields.state is None:
        return fields.model_copy(update={"state": MachineState.RUNNING_RESTRICTED})
    return fields


def fill(fields: NoteFields, answer: NoteFields) -> NoteFields:
    """A follow-up answer fills only empty fields; changing a stated field needs a correction."""
    update = {
        name: value
        for name in ("problem", "action", "state", "pending", "limit", "permit_no")
        if getattr(fields, name) is None and (value := getattr(answer, name)) is not None
    }
    if answer.hazards:
        update["hazards"] = tuple(dict.fromkeys((*fields.hazards, *answer.hazards)))
    return fields.model_copy(update=update) if update else fields


# Share of a phrase's words that must appear in what the operator said.
PHRASE_SUPPORT = 0.5


def supported_phrase(phrase: Phrase, transcript: str) -> bool:
    said = set(words(transcript))
    own = [w for w in words(phrase.src) if len(w) > 1]
    if not own:
        return False
    return sum(w in said for w in own) / len(own) >= PHRASE_SUPPORT


def guard_phrases(fields: NoteFields, transcript: str) -> NoteFields:
    """Drop any phrase the operator did not say: it is asked for instead of invented."""
    update = {
        name: None
        for name in ("problem", "action", "pending")
        if isinstance(value := getattr(fields, name), Phrase)
        and not supported_phrase(value, transcript)
    }
    return fields.model_copy(update=update) if update else fields
