"""A saved note, rendered for each person who will hear or read it.

The safety-bearing parts (machine, state, limit, class) come from templates in the listener's
language. Only the short free-text phrases are taken from the speaker (same language),
from the English the extractor wrote (English), or from Sarvam's translation (any other
language), and every translated phrase is glossary-checked. Renderings are stored as events,
so the next shift hears exactly what the supervisor can read.
"""

import asyncio
from typing import Literal

from paali.domain.events import NoteRendered
from paali.domain.model import NONE_SAID, Language, Phrase
from paali.language import lines_for
from paali.language.glossary import check
from paali.language.lines import NoteView
from paali.log.plantlog import PlantLog
from paali.understand.translate import Translates
from paali.views.plant import Note, PlantState, Rendering

FREE_FIELDS = ("problem", "action", "pending")
Method = Literal["source", "template", "template+translate"]


def view_of(state: PlantState, note: Note, language: Language, phrases: dict[str, str]) -> NoteView:
    machine = state.machines[note.machine_id]
    person = state.people.get(note.person_id)
    return NoteView(
        machine_number=machine.number,
        machine_name=machine.label(language),
        problem=phrases.get("problem"),
        action=phrases.get("action"),
        state=note.fields.state,
        pending=phrases.get("pending"),
        limit=note.fields.limit,
        hazards=note.fields.hazards,
        note_class=note.note_class,
        who=person.name if person else "",
        at=note.at,
        tz=state.plant.timezone,
    )


def own_phrases(note: Note, language: Language) -> dict[str, str] | None:
    """The phrases without translation, when the listener shares the speaker's language or
    reads English; None when they must be translated."""
    if language not in (note.language, Language.ENGLISH):
        return None
    out: dict[str, str] = {}
    for name in FREE_FIELDS:
        value = getattr(note.fields, name)
        if isinstance(value, Phrase):
            out[name] = value.src if language == note.language else value.en
        elif value == NONE_SAID:
            out[name] = NONE_SAID
    return out


class Renderer:
    def __init__(self, translator: Translates) -> None:
        self._translator = translator

    async def ensure(self, log: PlantLog, note: Note, language: Language) -> Rendering:
        """The stored rendering in this language, rendering and storing it first if needed."""
        if rendering := note.renderings.get(language):
            return rendering
        phrases, method, problems = await self._phrases(note, language)
        text = lines_for(language).note_text(view_of(log.state, note, language, phrases))
        await log.record(
            NoteRendered(
                note_id=note.note_id,
                issue_id=note.issue_id,
                language=language,
                text=text,
                method=method,
                phrases=phrases,
                glossary_ok=not problems,
                problems=tuple(problems),
            ),
            actor="system:render",
        )
        return log.state.notes[note.note_id].renderings[language]

    async def _phrases(
        self, note: Note, language: Language
    ) -> tuple[dict[str, str], Method, list[str]]:
        own = own_phrases(note, language)
        if own is not None:
            return own, "source" if language == note.language else "template", []
        phrases: dict[str, str] = {}
        problems: list[str] = []
        jobs: dict[str, Phrase] = {}
        for name in FREE_FIELDS:
            value = getattr(note.fields, name)
            if isinstance(value, Phrase):
                jobs[name] = value
            elif value == NONE_SAID:
                phrases[name] = NONE_SAID
        results = await asyncio.gather(
            *(self._translator.translate(p.src, note.language, language) for p in jobs.values())
        )
        for (name, phrase), translated in zip(jobs.items(), results, strict=True):
            if translated is None:
                phrases[name] = phrase.en  # English beats silence; flagged below
                problems.append(f"{name}: translation unavailable, English used")
                continue
            result = check(phrase.src, note.language, phrase.en, translated, language)
            phrases[name] = translated
            problems.extend(f"{name}: {p}" for p in result.problems)
        return phrases, "template+translate", problems


def listeners(state: PlantState, note: Note) -> set[Language]:
    """Every language the note must exist in: its machine's line, supervisors, English."""
    machine = state.machines[note.machine_id]
    wanted = {Language.ENGLISH, note.language}
    for person in state.people.values():
        if not person.lines or machine.line_id in person.lines:
            wanted.add(person.language)
    return wanted
