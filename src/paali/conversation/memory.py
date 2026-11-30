"""Answering "what happened last time on this machine?" from the machine's own records."""

from paali.domain.events import MemoryAsked
from paali.domain.model import Language, Phrase
from paali.language import lines_for
from paali.language.lines import PastIssue
from paali.log.plantlog import PlantLog
from paali.render.note import own_phrases
from paali.understand.recall import Candidate, Recalls
from paali.views.plant import Issue, Note, PlantState


def _summary_en(state: PlantState, issue: Issue) -> str:
    first = state.first_note(issue)
    parts: list[str] = []
    if isinstance(first.fields.problem, Phrase):
        parts.append(first.fields.problem.en)
    if isinstance(first.fields.action, Phrase):
        parts.append(f"action: {first.fields.action.en}")
    if issue.resolved and issue.resolved.how:
        parts.append(f"closed: {issue.resolved.how.en}")
    parts.extend(h.value for h in first.fields.hazards)
    return "; ".join(parts)


def _phrase(note: Note, language: Language, field: str) -> str | None:
    own = own_phrases(note, language)
    if own is not None:
        return own.get(field)
    if rendering := note.renderings.get(language):
        return rendering.phrases.get(field)
    value = getattr(note.fields, field)
    return value.en if isinstance(value, Phrase) else None


def past_issue(state: PlantState, issue: Issue, language: Language) -> PastIssue:
    first = state.first_note(issue)
    person = state.people.get(first.person_id)
    how = issue.resolved.how if issue.resolved else None
    how_text = None
    if how is not None and issue.resolved is not None:
        resolver = state.people.get(issue.resolved.person_id)
        same = resolver is not None and resolver.language == language
        how_text = how.src if same else how.en
    return PastIssue(
        opened_at=issue.opened_at,
        who=person.name if person else "",
        problem=_phrase(first, language, "problem") or "",
        action=_phrase(first, language, "action"),
        closed_at=issue.closed_at,
        how_closed=how_text,
        tz=state.plant.timezone,
    )


async def answer(
    log: PlantLog,
    recaller: Recalls,
    machine_id: str,
    person_id: str,
    session_id: str,
    question: str,
    language: Language,
) -> str:
    state = log.state
    # Past issues only: not the ones being reported in this very session.
    issues = sorted(
        (
            i
            for i in state.issues.values()
            if i.machine_id == machine_id
            and i.note_ids
            and state.first_note(i).session_id != session_id
        ),
        key=lambda i: i.opened_at,
        reverse=True,
    )
    candidates = [
        Candidate(i.issue_id, i.opened_at.date().isoformat(), _summary_en(state, i)) for i in issues
    ]
    matched = await recaller.match(question, candidates)
    lines = lines_for(language)
    text = (
        lines.memory_answer([past_issue(state, state.issues[i], language) for i in matched])
        if matched
        else lines.memory_none()
    )
    await log.record(
        MemoryAsked(
            session_id=session_id,
            machine_id=machine_id,
            person_id=person_id,
            question=question,
            matched_issue_ids=tuple(matched),
            answer=text,
        ),
        actor=f"person:{person_id}",
    )
    return text
