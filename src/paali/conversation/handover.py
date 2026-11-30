"""The outgoing operator's handover of one machine.

    ISSUES → CAPTURE → FOLLOW_UP (at most three questions) → CONFIRM ⇄ CORRECT → CAPTURE … → DONE

Open issues are read out first and the operator says whether each is the same, changed or
fixed, so a known problem cannot silently drop out of the handover. Then the operator speaks
freely; each problem becomes a draft, Paali asks only for what is missing, reads the draft
back (written by code), and saves it only on a yes. Nothing is ever lost: a draft that runs
out of corrections is saved for review, and one left unfinished is logged as abandoned.
"""

import logging
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from paali.conversation import memory
from paali.conversation.base import MAX_RETRIES, Expect, Reply
from paali.domain.events import (
    HandoverAbandoned,
    IssueCarriedForward,
    IssueOpened,
    IssueResolved,
    NoteRecorded,
    NothingToReport,
    SessionStarted,
    UtteranceHeard,
)
from paali.domain.model import (
    NONE_SAID,
    Language,
    NoteClass,
    NoteFields,
    Phrase,
    new_id,
)
from paali.language import lines_for
from paali.language.lines import Lines, NoteView
from paali.language.replies import (
    IssueUpdate,
    asks_advice,
    asks_history,
    nothing_more,
    words,
    yes_no,
)
from paali.language.replies import Reply as Said
from paali.log.plantlog import PlantLog
from paali.render.note import Renderer, view_of
from paali.understand.classify import classify
from paali.understand.decide import Decides
from paali.understand.extract import Draft, Heard, Hears, Intent, OpenIssueRef
from paali.understand.guard import fill, guard, guard_none, guard_phrases, infer_state
from paali.understand.recall import Recalls
from paali.views.plant import Issue

logger = logging.getLogger(__name__)

MAX_QUESTIONS = 3
MAX_CORRECTIONS = 2


class Stage(StrEnum):
    ISSUES = "issues"
    CAPTURE = "capture"
    FOLLOW_UP = "follow_up"
    CONFIRM = "confirm"
    CORRECT = "correct"
    DONE = "done"


@dataclass
class _Working:
    """The draft being completed and confirmed."""

    issue_ref: str
    fields: NoteFields
    transcript: list[str] = field(default_factory=lambda: [])
    audio: list[str] = field(default_factory=lambda: [])
    asked: set[str] = field(default_factory=lambda: set())
    asking: str | None = None
    corrections: int = 0


@dataclass
class HandoverCall:
    log: PlantLog
    extractor: Hears
    decider: Decides
    renderer: Renderer
    recaller: Recalls
    machine_id: str
    person_id: str
    session_id: str = field(default_factory=lambda: new_id("s"))
    channel: str = "web"
    stage: Stage = Stage.CAPTURE
    saved: list[str] = field(default_factory=lambda: [])  # note ids, for the after-call work
    touched: int = 0  # open issues carried forward or resolved
    _issues: list[Issue] = field(default_factory=lambda: [])
    # Drafts still to confirm, each with the words (and recording) it came from.
    _queue: list[tuple[Draft, str, str | None]] = field(default_factory=lambda: [])
    _work: _Working | None = None
    # The demo lets a visitor hand over as Ramesh in English; a real person speaks their own.
    language_override: Language | None = None
    _last: str = ""
    _silence: int = 0  # empty turns in a row
    _unclear: int = 0  # turns that didn't answer the current question
    _questions: int = 0

    @property
    def language(self) -> Language:
        return self.language_override or self.log.state.people[self.person_id].language

    @property
    def _who(self) -> str:
        return self.log.state.people[self.person_id].name

    @property
    def _lines(self) -> Lines:
        return lines_for(self.language)

    @property
    def _actor(self) -> str:
        return f"person:{self.person_id}"

    def _machine(self) -> tuple[int, str]:
        machine = self.log.state.machines[self.machine_id]
        return machine.number, machine.label(self.language)

    # --- protocol ------------------------------------------------------------

    async def opening(self) -> Reply:
        await self.log.record(
            SessionStarted(
                session_id=self.session_id,
                flow="handover",
                machine_id=self.machine_id,
                person_id=self.person_id,
                language=self.language,
                channel="simulator" if self.channel == "simulator" else "web",
            ),
            actor=self._actor,
        )
        number, name = self._machine()
        self._issues = list(self.log.state.open_issues(self.machine_id))
        if self._issues:
            self.stage = Stage.ISSUES
            intro = self._lines.open_issues_intro(number, name, len(self._issues), self._who)
            return self._ask(await self._issue_question(self._issues[0]), prefix=intro)
        self.stage = Stage.CAPTURE
        return self._ask(self._lines.ask_report(number, name, first=True, who=self._who))

    async def hear(self, text: str, audio_hash: str | None = None) -> Reply:
        text = text.strip()
        if text:
            await self.log.record(
                UtteranceHeard(
                    session_id=self.session_id,
                    machine_id=self.machine_id,
                    speaker=self.person_id,
                    text=text,
                    audio_hash=audio_hash,
                ),
                actor=self._actor,
            )
        if self._work is not None and text:
            self._work.transcript.append(text)
            if audio_hash:
                self._work.audio.append(audio_hash)
        if not text:
            return await self._retry()
        self._silence = 0
        match self.stage:
            case Stage.ISSUES:
                return await self._on_issue_update(text)
            case Stage.CAPTURE:
                return await self._on_capture(text, audio_hash)
            case Stage.FOLLOW_UP:
                return await self._on_follow_up(text)
            case Stage.CONFIRM:
                return await self._on_confirm(text)
            case Stage.CORRECT:
                return await self._on_correction(text)
            case Stage.DONE:
                return Reply("", self.language, expects="none", end=True)

    async def close(self, reason: str) -> None:
        if self.stage == Stage.DONE:
            return
        work = self._work
        if work is not None or (self._queue and not self.saved):
            await self.log.record(
                HandoverAbandoned(
                    session_id=self.session_id,
                    machine_id=self.machine_id,
                    person_id=self.person_id,
                    reason=reason,
                    draft=work.fields if work else None,
                    transcript=tuple(work.transcript) if work else (),
                ),
                actor="agent:handover",
            )
        self.stage = Stage.DONE

    def snapshot(self) -> dict[str, Any]:
        work = self._work
        return {
            "flow": "handover",
            "stage": self.stage.value,
            "machine_id": self.machine_id,
            "draft": work.fields.model_dump(mode="json", exclude_none=True) if work else None,
            "saved": len(self.saved),
        }

    # --- stages --------------------------------------------------------------

    async def _issue_question(self, issue: Issue) -> str:
        note = self.log.state.latest_note(issue)
        rendering = await self.renderer.ensure(self.log, note, self.language)
        view = view_of(self.log.state, note, self.language, rendering.phrases)
        return f"{self._lines.issue_summary(view)} {self._lines.ask_issue_update()}"

    async def _on_issue_update(self, text: str) -> Reply:
        issue = self._issues[0]
        decision = await self.decider.issue_update(self._last, text)
        match decision.update:
            case IssueUpdate.SAME:
                await self._carry_forward(issue)
                return await self._next_issue(self._lines.carried_forward())
            case IssueUpdate.FIXED:
                how = await self._how_fixed(issue, text)
                needs_signoff = issue.note_class == NoteClass.SAFETY_CRITICAL
                await self.log.record(
                    IssueResolved(
                        issue_id=issue.issue_id,
                        machine_id=self.machine_id,
                        person_id=self.person_id,
                        how=how,
                        needs_signoff=needs_signoff,
                    ),
                    actor=self._actor,
                )
                self.touched += 1
                return await self._next_issue(self._lines.resolved(needs_signoff))
            case IssueUpdate.CHANGED:
                self._issues.pop(0)
                self.touched += 1
                heard = await self._extract(text, [self._ref(issue)])
                fields = heard.drafts[0].fields if heard.drafts else NoteFields()
                self._queue = [(Draft(issue.issue_id, fields), text, None)]
                return await self._start_next_draft(prefix="")
            case IssueUpdate.UNCLEAR:
                self._unclear += 1
                if self._unclear > MAX_RETRIES:
                    # Not knowing is not "fixed": keep telling the next shift.
                    await self._carry_forward(issue)
                    return await self._next_issue(self._lines.carried_forward())
                return self._ask(self._lines.ask_issue_update(), prefix=self._lines.not_heard())

    async def _carry_forward(self, issue: Issue) -> None:
        await self.log.record(
            IssueCarriedForward(
                issue_id=issue.issue_id,
                machine_id=self.machine_id,
                person_id=self.person_id,
                session_id=self.session_id,
            ),
            actor=self._actor,
        )
        self.touched += 1

    async def _how_fixed(self, issue: Issue, text: str) -> Phrase | None:
        heard = await self._extract(text, [self._ref(issue)])
        for draft in heard.drafts:
            if isinstance(draft.fields.action, Phrase):
                return draft.fields.action
        return None

    async def _next_issue(self, said: str) -> Reply:
        self._issues.pop(0)
        if self._issues:
            return self._ask(await self._issue_question(self._issues[0]), prefix=said)
        self.stage = Stage.CAPTURE
        number, name = self._machine()
        return self._ask(self._lines.ask_report(number, name, first=False), prefix=said)

    async def _on_capture(self, text: str, audio_hash: str | None) -> Reply:
        if nothing_more(text):
            return await self._finish()
        if asks_advice(text):
            number, name = self._machine()
            question = self._lines.ask_report(number, name, first=False)
            return self._ask(question, prefix=self._lines.no_advice())
        if yes_no(text) == Said.YES:  # "haan" to "anything else?": they have more to say
            return self._ask(self._lines.go_ahead())
        heard = await self._extract(
            text, [self._ref(i) for i in self.log.state.open_issues(self.machine_id)]
        )
        if heard.intent == Intent.NOTHING and not heard.drafts:
            return await self._finish()
        if heard.intent == Intent.ASK_HISTORY or (asks_history(text) and not heard.drafts):
            said = await memory.answer(
                self.log,
                self.recaller,
                self.machine_id,
                self.person_id,
                self.session_id,
                text,
                self.language,
            )
            number, name = self._machine()
            return self._ask(self._lines.ask_report(number, name, first=False), prefix=said)
        if not heard.drafts:
            # Something Paali can't use is not silence: say what it is for, don't "mishear".
            self._unclear += 1
            if self._unclear > MAX_RETRIES:
                return await self._finish()
            return self._ask(self._lines.off_topic())
        self._queue = [(draft, text, audio_hash) for draft in heard.drafts]
        return await self._start_next_draft(prefix="")

    async def _start_next_draft(self, prefix: str) -> Reply:
        draft, text, audio_hash = self._queue.pop(0)
        fields = draft.fields
        issue = self.log.state.issues.get(draft.issue_ref)
        if issue is not None and issue.is_open:
            # An update states the whole issue as it is now: the last note, with the changes.
            fields = self.log.state.latest_note(issue).fields.merged(fields)
            ref = issue.issue_id
        else:
            ref = "new"
        self._work = _Working(issue_ref=ref, fields=fields)
        if text:
            self._work.transcript.append(text)
        if audio_hash:
            self._work.audio.append(audio_hash)
        self._questions = 0
        problem = _src(fields.problem)
        echo = self._lines.heard_problem(problem) if problem and problem != NONE_SAID else ""
        return await self._next_question_or_readback(prefix, echo)

    async def _next_question_or_readback(self, prefix: str = "", echo: str = "") -> Reply:
        """Ask for the next missing field (saying back the gist first), or read the note back."""
        work = self._work
        assert work is not None
        transcript = " ".join(work.transcript)
        work.fields, dropped = guard(work.fields, transcript)
        work.fields = infer_state(guard_phrases(guard_none(work.fields, transcript), transcript))
        if dropped:
            work.asked.discard("limit")
        missing = [f for f in work.fields.missing() if f not in work.asked]
        if dropped and "limit" not in work.asked:
            missing.insert(0, "limit")
        if missing and self._questions < MAX_QUESTIONS:
            asking = missing[0]
            work.asking = asking
            work.asked.add(asking)
            self._questions += 1
            self.stage = Stage.FOLLOW_UP
            parameter = work.fields.limit.parameter if work.fields.limit else None
            return self._ask(self._lines.ask_field(asking, parameter), prefix=_join(prefix, echo))
        return self._readback(prefix)

    def _view(self) -> NoteView:
        work = self._work
        assert work is not None
        state = self.log.state
        note_class, _ = classify(work.fields, " ".join(work.transcript))
        machine = state.machines[self.machine_id]
        person = state.people[self.person_id]
        return NoteView(
            machine_number=machine.number,
            machine_name=machine.label(self.language),
            problem=_src(work.fields.problem),
            action=_src(work.fields.action),
            state=work.fields.state,
            pending=_src(work.fields.pending),
            limit=work.fields.limit,
            hazards=work.fields.hazards,
            note_class=note_class,
            who=person.name,
            at=self.log.now(),
            tz=state.plant.timezone,
        )

    def _readback(self, prefix: str = "") -> Reply:
        self.stage = Stage.CONFIRM
        return self._ask(self._lines.readback(self._view()), prefix=prefix, expects="short")

    async def _on_follow_up(self, text: str) -> Reply:
        work = self._work
        assert work is not None
        heard = await self._extract(text, [], draft=work.fields, asked=self._last)
        update = heard.drafts[0].fields if heard.drafts else NoteFields()
        work.fields = fill(work.fields, guard_phrases(guard_none(update, text), text))
        # "Kuch nahi" to "what did you do?" is an answer: nothing was done.
        unanswered = (
            work.asking in ("action", "pending") and getattr(work.fields, work.asking) is None
        )
        if unanswered and work.asking and nothing_more(text):
            work.fields = work.fields.model_copy(update={work.asking: NONE_SAID})
        return await self._next_question_or_readback()

    async def _on_confirm(self, text: str) -> Reply:
        decision = await self.decider.yes_no(self._last, text)
        if decision.reply == Said.YES:
            return await self._save(confirmed=True)
        carries_content = len(words(text)) > 2
        if decision.reply == Said.NO and not carries_content:
            self.stage = Stage.CORRECT
            return self._ask(self._lines.ask_what_is_wrong())
        if decision.reply == Said.UNCLEAR and not carries_content:
            self._unclear += 1
            if self._unclear > MAX_RETRIES:
                return await self._save(confirmed=False)
            return self._ask(self._last, prefix=self._lines.say_yes_or_no(), expects="short")
        return await self._on_correction(text)

    async def _on_correction(self, text: str) -> Reply:
        work = self._work
        assert work is not None
        work.corrections += 1
        heard = await self._extract(text, [], draft=work.fields, asked=self._last)
        if heard.drafts:
            work.fields = work.fields.merged(heard.drafts[0].fields)
        if work.corrections > MAX_CORRECTIONS:
            return await self._save(confirmed=False)
        work.fields, dropped = guard(work.fields, " ".join(work.transcript))
        if dropped:
            return await self._next_question_or_readback()
        return self._readback()

    async def _save(self, confirmed: bool) -> Reply:
        work = self._work
        assert work is not None
        transcript = " ".join(work.transcript)
        note_class, reasons = classify(work.fields, transcript)
        note_id = new_id("n")
        issue_id = work.issue_ref
        if issue_id == "new":
            issue_id = new_id("is")
            await self.log.record(
                IssueOpened(issue_id=issue_id, machine_id=self.machine_id, note_id=note_id),
                actor=self._actor,
            )
        await self.log.record(
            NoteRecorded(
                note_id=note_id,
                issue_id=issue_id,
                machine_id=self.machine_id,
                person_id=self.person_id,
                session_id=self.session_id,
                language=self.language,
                fields=work.fields,
                note_class=note_class,
                class_reasons=reasons,
                readback=self._lines.readback(self._view()),
                corrections=work.corrections,
                confirmed=confirmed,
                transcript=tuple(work.transcript),
                audio=tuple(work.audio),
            ),
            actor=self._actor,
        )
        self.saved.append(note_id)
        self._work = None
        said = self._lines.saved() if confirmed else self._lines.saved_for_review()
        if self._queue:
            return await self._start_next_draft(prefix=said)
        self.stage = Stage.CAPTURE
        number, name = self._machine()
        return self._ask(self._lines.ask_report(number, name, first=False), prefix=said)

    async def _finish(self) -> Reply:
        self.stage = Stage.DONE
        if not self.saved and not self.touched:
            await self.log.record(
                NothingToReport(
                    session_id=self.session_id,
                    machine_id=self.machine_id,
                    person_id=self.person_id,
                ),
                actor=self._actor,
            )
            return Reply(self._lines.nothing_to_report(), self.language, "none", end=True)
        return Reply(self._lines.handover_done(), self.language, "none", end=True)

    async def _retry(self) -> Reply:
        self._silence += 1
        if self._silence <= MAX_RETRIES:
            return self._ask(self._last, prefix=self._lines.not_heard())
        if self._work is not None:
            await self._save(confirmed=False)
            self.stage = Stage.DONE
            return Reply(self._lines.giving_up(), self.language, "none", end=True)
        await self.close("could not hear the operator")
        return Reply(self._lines.giving_up(), self.language, "none", end=True)

    # --- helpers -------------------------------------------------------------

    def _ask(self, question: str, prefix: str = "", expects: Expect = "speech") -> Reply:
        """Say `prefix` (an acknowledgement) then `question`; a re-ask repeats only the question."""
        if question != self._last:
            self._unclear = 0  # a new question starts a fresh count of confusing answers
        self._last = question
        return Reply(_join(prefix, question), self.language, expects=expects, show=self.snapshot())

    def _ref(self, issue: Issue) -> OpenIssueRef:
        note = self.log.state.latest_note(issue)
        problem = note.fields.problem
        return OpenIssueRef(issue.issue_id, problem.en if problem else "")

    async def _extract(
        self,
        text: str,
        open_issues: list[OpenIssueRef],
        draft: NoteFields | None = None,
        asked: str | None = None,
    ) -> Heard:
        """What the extractor heard; a failed call is heard as nothing, and Paali re-asks."""
        machine = self.log.state.machines[self.machine_id].label(Language.ENGLISH)
        try:
            return await self.extractor.hear(
                text, self.language, machine, open_issues, draft, asked
            )
        except Exception:
            logger.warning("extract_failed", exc_info=True)
            return Heard(Intent.OTHER, ())


def _src(value: object) -> str | None:
    if isinstance(value, Phrase):
        return value.src
    return NONE_SAID if value == NONE_SAID else None


def _join(prefix: str, text: str) -> str:
    return f"{prefix} {text}".strip()
