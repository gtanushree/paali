"""From what an operator said to draft notes, in one tool call.

`sarvam-105b-conversations` does this on the live path because it answers in a few hundred
milliseconds from India. The model only fills fields: numbers are then checked against the
transcript (guard.py), the class is set by rules (classify.py), and everything Paali says
back is written by code.
"""

import json
import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from openai import AsyncOpenAI
from pydantic import BaseModel, ValidationError

from paali.domain.model import (
    NONE_SAID,
    FreeField,
    Hazard,
    Language,
    Limit,
    LimitParameter,
    MachineState,
    NoteFields,
    Phrase,
    Unit,
)
from paali.language.numbers import heard_numbers
from paali.settings import Settings
from paali.understand.guard import fill
from paali.understand.sarvam import chat_client

logger = logging.getLogger(__name__)

MAX_TOKENS = 600


class Intent(StrEnum):
    REPORT = "report"  # handing over something about the machine
    NOTHING = "nothing"  # nothing (more) to hand over
    ASK_HISTORY = "ask_history"  # a question about the machine's past
    OTHER = "other"


@dataclass(frozen=True)
class OpenIssueRef:
    issue_id: str
    summary_en: str


@dataclass(frozen=True)
class Draft:
    issue_ref: str  # "new" or an open issue id
    fields: NoteFields


@dataclass(frozen=True)
class Heard:
    intent: Intent
    drafts: tuple[Draft, ...]


class Hears(Protocol):
    async def hear(
        self,
        text: str,
        language: Language,
        machine: str,
        open_issues: list[OpenIssueRef],
        draft: NoteFields | None = None,
        asked: str | None = None,
    ) -> Heard: ...


SYSTEM = """You turn what a factory operator in India says at a machine into handover notes.
The operator speaks {language}, often mixed with English words. The machine is {machine};
never ask about or record which machine it is.

Call the record tool exactly once.
- intent: report if they describe a problem, a fix, the machine's state, a limit or pending
  work; nothing if they say there is nothing (more) to hand over ("bas", "kuch nahi",
  "அவ்வளவுதான்", "that's all"); ask_history if they ask what happened before on this machine;
  otherwise other.
- notes: one entry per separate problem. A limit, an action or pending work about the same
  problem belongs in that problem's note, not a note of its own. Use issue_ref "new" unless
  it is clearly about one of the open issues listed below, then use that issue's id.
- Fill only what the operator actually said in this message. Never guess. Leave a field
  null if it was not mentioned. Use "none" ONLY when they explicitly say nothing was done or
  nothing is pending ("kuch nahi kiya", "baaki kuch nahi", "எதுவும் இல்லை").
- problem: what is wrong. action: what was already done about it. pending: work still to be
  done (replace, repair, check, clean, call maintenance). "bearing badalna hai" is pending.
- problem, action, pending: a short phrase each. "src" is the operator's own words, trimmed,
  in the script they used; "en" is the same in plain English.
- state: running, running_restricted (running but with a limit), stopped, locked_out.
- limit: only if they gave a number. "60% se upar mat chalana" (don't run above 60%) is
  {{"parameter":"speed","bound":"max","value":60,"unit":"percent"}}. An instruction not to
  run above or below a number is always the limit, never pending work.
- hazards: every one that applies: guard_bypassed, interlock_bypassed, leak, overheating,
  electrical, temporary_fix (a jugaad or temporary repair, tape, temporary grease),
  maintenance_in_progress, permit_open, abnormal_noise, vibration, fire_risk, other.
- permit_no: a work permit number if they said one.
{open_issues}{context}"""

_PHRASE: dict[str, Any] = {
    "anyOf": [
        {
            "type": "object",
            "properties": {"src": {"type": "string"}, "en": {"type": "string"}},
            "required": ["src", "en"],
        },
        {"type": "string", "enum": [NONE_SAID]},
        {"type": "null"},
    ]
}

RECORD_TOOL: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "record",
        "description": "Record what the operator said about the machine.",
        "parameters": {
            "type": "object",
            "properties": {
                "intent": {"type": "string", "enum": [i.value for i in Intent]},
                "notes": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "issue_ref": {"type": "string"},
                            "problem": _PHRASE,
                            "action": _PHRASE,
                            "state": {
                                "type": ["string", "null"],
                                "enum": [s.value for s in MachineState] + [None],
                            },
                            "pending": _PHRASE,
                            "limit": {
                                "anyOf": [
                                    {
                                        "type": "object",
                                        "properties": {
                                            "parameter": {
                                                "type": "string",
                                                "enum": [p.value for p in LimitParameter],
                                            },
                                            "bound": {"type": "string", "enum": ["max", "min"]},
                                            "value": {"type": "number"},
                                            "unit": {
                                                "type": "string",
                                                "enum": [u.value for u in Unit],
                                            },
                                        },
                                        "required": ["parameter", "value"],
                                    },
                                    {"type": "null"},
                                ]
                            },
                            "hazards": {
                                "type": "array",
                                "items": {"type": "string", "enum": [h.value for h in Hazard]},
                            },
                            "permit_no": {"type": ["string", "null"]},
                        },
                        "required": ["issue_ref"],
                    },
                },
            },
            "required": ["intent", "notes"],
        },
    },
}

_LANGUAGE_NAMES = {Language.HINDI: "Hindi", Language.TAMIL: "Tamil", Language.ENGLISH: "English"}


class _RawNote(BaseModel):
    issue_ref: str = "new"
    problem: Phrase | str | None = None
    action: Phrase | str | None = None
    state: MachineState | None = None
    pending: Phrase | str | None = None
    limit: Limit | None = None
    hazards: list[Hazard] = []
    permit_no: str | None = None


def _is_none(text: str) -> bool:
    return text.strip().strip(".").lower() in (NONE_SAID, "null", "nothing", "n/a")


def _free(value: Phrase | str | None) -> FreeField:
    """A phrase, "none", or None. Models sometimes spell "none" as a phrase (that is "none")
    and sometimes return an empty phrase (that is not said)."""
    if isinstance(value, str):
        if not value.strip():
            return None
        return NONE_SAID if _is_none(value) else Phrase(src=value, en=value)
    if isinstance(value, Phrase):
        if not value.src.strip():
            return None
        if _is_none(value.src) or _is_none(value.en):
            return NONE_SAID
    return value


def _limit_is_not_a_phrase(draft: Draft) -> Draft:
    """ "Don't run above 60%" is the limit, even when a model also files it as the problem,
    the action or the pending work: a phrase that restates the limit's number is dropped."""
    fields = draft.fields
    if fields.limit is None:
        return draft
    value = fields.limit.value
    update = {
        name: None
        for name in ("problem", "action", "pending")
        if isinstance(phrase := getattr(fields, name), Phrase)
        and value in heard_numbers(f"{phrase.src} {phrase.en}")
    }
    return Draft(draft.issue_ref, fields.model_copy(update=update)) if update else draft


def consolidate(drafts: list[Draft]) -> list[Draft]:
    """One problem, one note. A draft with no problem of its own (only a limit, an action or
    pending work) belongs to the problem stated before it, or failing that, the first one."""
    drafts = [_limit_is_not_a_phrase(d) for d in drafts]
    with_problem = [d for d in drafts if d.fields.problem is not None or d.issue_ref != "new"]
    if not with_problem:
        return drafts[:1] if drafts else []
    out = list(with_problem)
    owner = 0
    for draft in drafts:
        if draft in with_problem:
            owner = out.index(draft)
            continue
        target = out[owner]
        out[owner] = Draft(target.issue_ref, fill(target.fields, draft.fields))
    return out


def _problem(value: Phrase | str | None) -> Phrase | None:
    free = _free(value)
    return free if isinstance(free, Phrase) else None


def parse_record(tool_calls: Any, text: str) -> Heard:
    """The tool call as Heard; a missing or unreadable call is OTHER with no drafts."""
    if not tool_calls:
        logger.warning("extract_no_tool_call")
        return Heard(Intent.OTHER, ())
    try:
        args = json.loads(tool_calls[0].function.arguments)
        intent = Intent(args.get("intent", Intent.OTHER))
        drafts: list[Draft] = []
        for raw in args.get("notes") or []:
            note = _RawNote.model_validate(raw)
            fields = NoteFields(
                problem=_problem(note.problem),
                action=_free(note.action),
                state=note.state,
                pending=_free(note.pending),
                limit=note.limit,
                hazards=tuple(dict.fromkeys(note.hazards)),
                permit_no=note.permit_no,
            )
            drafts.append(Draft(note.issue_ref or "new", fields))
        return Heard(intent, tuple(consolidate(drafts)))
    except (json.JSONDecodeError, ValueError, ValidationError) as error:
        logger.warning("extract_bad_tool_call: %s", error)
        return Heard(Intent.OTHER, ())


class Extractor:
    def __init__(self, settings: Settings, client: AsyncOpenAI | None = None) -> None:
        self._client = client or chat_client(settings)
        self._model = settings.extract_model

    async def hear(
        self,
        text: str,
        language: Language,
        machine: str,
        open_issues: list[OpenIssueRef],
        draft: NoteFields | None = None,
        asked: str | None = None,
    ) -> Heard:
        listed = ""
        if open_issues:
            rows = "\n".join(f"- {i.issue_id}: {i.summary_en}" for i in open_issues)
            listed = f"\nOpen issues on this machine:\n{rows}\n"
        context = ""
        if draft is not None:
            missing = ", ".join(draft.missing()) or "none"
            context = (
                "\nThe operator is completing or correcting this note; return one note with "
                "only the fields this message states, with the same issue_ref. Put each part "
                "of the answer in the field it belongs to, whatever was asked. "
                f"Note so far: {draft.model_dump_json(exclude_none=True)}. "
                f"Fields still missing: {missing}."
            )
            if asked:
                context += f"\nPaali just asked: {asked}"
        response = await self._client.chat.completions.create(
            model=self._model,
            messages=[
                {
                    "role": "system",
                    "content": SYSTEM.format(
                        language=_LANGUAGE_NAMES[language],
                        machine=machine,
                        open_issues=listed,
                        context=context,
                    ),
                },
                {"role": "user", "content": text},
            ],
            tools=[RECORD_TOOL],  # type: ignore[list-item]
            tool_choice="required",
            max_tokens=MAX_TOKENS,
            temperature=0,
        )
        return parse_record(response.choices[0].message.tool_calls, text)
