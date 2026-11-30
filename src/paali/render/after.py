"""The work after a note is saved: render it for every listener, then have Claude check it.

Runs in the background, never on the live turn. Each step appends events; none edits one.
A failure of one step is logged and leaves the note flagged, never lost.
"""

import asyncio
import logging

from paali.domain.events import NoteReclassified, NoteReviewed
from paali.domain.model import Language, NoteClass
from paali.log.plantlog import PlantLog
from paali.render.note import Renderer, listeners
from paali.understand.review import Reviews
from paali.views.plant import Note

logger = logging.getLogger(__name__)

REVIEWER_ACTOR = "system:review"


async def after_note(
    log: PlantLog, note_id: str, renderer: Renderer, reviewer: Reviews | None, reviewer_name: str
) -> None:
    note = log.state.notes[note_id]
    for language in sorted(listeners(log.state, note)):
        try:
            await renderer.ensure(log, note, language)
        except Exception:
            logger.exception("render_failed")
    if reviewer is None:
        return
    await asyncio.gather(
        _review_fields(log, note, reviewer, reviewer_name),
        *(
            _review_rendering(log, note, language, reviewer, reviewer_name)
            for language, rendering in note.renderings.items()
            if rendering.method == "template+translate"
        ),
    )


async def _review_fields(log: PlantLog, note: Note, reviewer: Reviews, name: str) -> None:
    try:
        verdict = await reviewer.check_note(list(note.transcript), note.fields, note.note_class)
    except Exception as error:
        logger.warning("review_failed: %s", type(error).__name__)
        await log.record(
            NoteReviewed(
                note_id=note.note_id,
                issue_id=note.issue_id,
                reviewer=name,
                verdict="needs_review",
                problems=("automatic check unavailable",),
                summary="The automatic check could not run; review by hand.",
            ),
            actor=REVIEWER_ACTOR,
        )
        return
    await log.record(
        NoteReviewed(
            note_id=note.note_id,
            issue_id=note.issue_id,
            reviewer=name,
            verdict=verdict.verdict,
            problems=tuple(verdict.problems),
            summary=verdict.summary,
        ),
        actor=REVIEWER_ACTOR,
    )
    if verdict.class_too_low and note.note_class < NoteClass.SAFETY_CRITICAL:
        await log.record(
            NoteReclassified(
                note_id=note.note_id,
                issue_id=note.issue_id,
                from_class=note.note_class,
                to_class=NoteClass.SAFETY_CRITICAL,
                by=REVIEWER_ACTOR,
                reason=verdict.summary,
            ),
            actor=REVIEWER_ACTOR,
        )


async def _review_rendering(
    log: PlantLog, note: Note, language: Language, reviewer: Reviews, name: str
) -> None:
    rendering = note.renderings[language]
    source = log.state.notes[note.note_id].renderings.get(note.language)
    source_text = source.text if source else " ".join(note.transcript)
    try:
        verdict = await reviewer.check_rendering(
            source_text, note.language.value, rendering.text, language.value
        )
    except Exception as error:
        logger.warning("render_review_failed: %s", type(error).__name__)
        return
    await log.record(
        NoteReviewed(
            note_id=note.note_id,
            issue_id=note.issue_id,
            language=language,
            reviewer=name,
            verdict="verified" if verdict.faithful else "needs_review",
            problems=tuple(verdict.problems),
            summary="Translation keeps the meaning."
            if verdict.faithful
            else "Translation may change the meaning.",
        ),
        actor=REVIEWER_ACTOR,
    )
