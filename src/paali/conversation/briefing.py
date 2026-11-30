"""The incoming operator's briefing on one machine, and their acknowledgement.

Safety notes come first, each in the listener's language, and each needs an acknowledgement:
saying the limit back when the note has one (teach-back), otherwise a clear yes. "Original"
plays the outgoing operator's own recording; "again" repeats. A question about the machine's
past is answered from its records. Paali says on every acknowledgement that acknowledging does
not make the machine safe.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from paali.conversation import memory
from paali.conversation.base import MAX_RETRIES, Reply
from paali.domain.events import IssueAcknowledged, SessionStarted, UtteranceHeard
from paali.domain.model import Language, ShiftInstance, new_id
from paali.language import lines_for
from paali.language.lines import Lines
from paali.language.numbers import heard_numbers
from paali.language.replies import Reply as Said
from paali.language.replies import Request, asks_advice, asks_history, request, yes_no
from paali.log.plantlog import PlantLog
from paali.render.note import Renderer
from paali.understand.decide import Decides
from paali.understand.recall import Recalls
from paali.views.plant import Issue

# Wrong limits said back before Paali stops asking and leaves it to the supervisor.
MAX_TEACH_BACK_MISSES = 2


class Stage(StrEnum):
    ACK = "ack"
    DONE = "done"


@dataclass
class BriefingCall:
    log: PlantLog
    decider: Decides
    renderer: Renderer
    recaller: Recalls
    machine_id: str
    person_id: str
    session_id: str = field(default_factory=lambda: new_id("s"))
    channel: str = "web"
    stage: Stage = Stage.ACK
    acknowledged: list[str] = field(default_factory=lambda: [])
    _shift: ShiftInstance | None = None
    _safety: list[Issue] = field(default_factory=lambda: [])
    _others: list[Issue] = field(default_factory=lambda: [])
    _current_text: str = ""
    _question: str = ""
    language_override: Language | None = None
    _misses: int = 0  # wrong limits said back, or a "no"
    _yeses: int = 0  # plain yeses to a teach-back question
    _retries: int = 0  # empty or unusable turns

    @property
    def language(self) -> Language:
        return self.language_override or self.log.state.people[self.person_id].language

    @property
    def _lines(self) -> Lines:
        return lines_for(self.language)

    @property
    def _actor(self) -> str:
        return f"person:{self.person_id}"

    async def opening(self) -> Reply:
        state = self.log.state
        await self.log.record(
            SessionStarted(
                session_id=self.session_id,
                flow="briefing",
                machine_id=self.machine_id,
                person_id=self.person_id,
                language=self.language,
                channel="simulator" if self.channel == "simulator" else "web",
            ),
            actor=self._actor,
        )
        self._shift = state.incoming_shift(self.log.now())
        self._safety = state.unacknowledged(self._shift, self.machine_id)
        waiting = {i.issue_id for i in self._safety}
        self._others = [i for i in state.open_issues(self.machine_id) if i.issue_id not in waiting]
        machine = state.machines[self.machine_id]
        intro = self._lines.brief_intro(
            machine.number,
            machine.label(self.language),
            len(self._safety),
            len(self._others),
            state.people[self.person_id].name,
        )
        if not self._safety:
            return await self._finish(intro)
        return await self._present(intro)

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
        if self.stage == Stage.DONE:
            return Reply("", self.language, expects="none", end=True)
        if not text:
            return self._retry()
        match request(text):
            case Request.REPEAT:
                return self._ask(f"{self._current_text} {self._question}")
            case Request.ORIGINAL:
                note = self.log.state.latest_note(self._safety[0])
                return Reply(
                    f"{self._lines.playing_original()} {self._question}",
                    self.language,
                    play=note.audio,
                    show=self.snapshot(),
                )
            case None:
                pass
        if asks_advice(text):
            return self._ask(f"{self._lines.no_advice()} {self._question}")
        issue = self._safety[0]
        limit = self.log.state.latest_note(issue).fields.limit
        if limit is not None and self.log.state.plant.teach_back:
            return await self._teach_back(issue, text, limit.value)
        decision = await self.decider.yes_no(self._question, text, safety=True)
        if decision.reply == Said.YES:
            return await self._acknowledge(issue, "voice", text)
        if _is_question(text):
            return await self._answer_question(text)
        if decision.reply == Said.NO:
            self._misses += 1
            if self._misses >= MAX_TEACH_BACK_MISSES:
                return await self._skip(self._lines.teach_back_failed())
            return self._ask(f"{self._current_text} {self._question}")
        return self._retry()

    async def close(self, reason: str) -> None:
        self.stage = Stage.DONE

    def snapshot(self) -> dict[str, Any]:
        return {
            "flow": "briefing",
            "stage": self.stage.value,
            "machine_id": self.machine_id,
            "waiting": [i.issue_id for i in self._safety],
            "acknowledged": list(self.acknowledged),
            "shift": self._shift.id if self._shift else None,
        }

    # --- steps ----------------------------------------------------------------

    async def _present(self, prefix: str = "") -> Reply:
        issue = self._safety[0]
        note = self.log.state.latest_note(issue)
        rendering = await self.renderer.ensure(self.log, note, self.language)
        text = rendering.text
        if not rendering.glossary_ok:
            text = f"{text} {self._lines.translation_unchecked()}"
        limit = note.fields.limit
        teach_back = limit is not None and self.log.state.plant.teach_back
        self._current_text = text
        self._question = (
            self._lines.ask_teach_back(limit)
            if teach_back and limit is not None
            else self._lines.ask_ack()
        )
        self._misses = 0
        self._yeses = 0
        self._retries = 0
        return self._ask(f"{prefix} {text} {self._question}".strip())

    async def _teach_back(self, issue: Issue, text: str, expected: float) -> Reply:
        numbers = heard_numbers(text)
        limit = self.log.state.latest_note(issue).fields.limit
        assert limit is not None
        if any(abs(n - expected) < 1e-6 for n in numbers):
            return await self._acknowledge(issue, "teach_back", text)
        if not numbers:
            if _is_question(text):
                return await self._answer_question(text)
            if yes_no(text) == Said.YES:
                # "Yes" is the natural answer to "got it?". Ask once for just the number; a
                # second plain yes is taken as a spoken acknowledgement, not a failure.
                self._yeses += 1
                if self._yeses >= 2:
                    return await self._acknowledge(issue, "voice", text)
                self._question = self._lines.say_the_number(limit)
                return self._ask(self._question)
            if yes_no(text) != Said.NO:
                return self._retry()
        self._misses += 1
        if self._misses >= MAX_TEACH_BACK_MISSES:
            return await self._skip(self._lines.teach_back_failed())
        self._question = self._lines.teach_back_wrong(limit)
        return self._ask(self._question)

    async def _acknowledge(self, issue: Issue, method: str, heard: str) -> Reply:
        assert self._shift is not None
        note = self.log.state.latest_note(issue)
        await self.log.record(
            IssueAcknowledged(
                issue_id=issue.issue_id,
                shift_id=self._shift.id,
                note_id=note.note_id,
                person_id=self.person_id,
                method="teach_back" if method == "teach_back" else "voice",
                heard=heard,
            ),
            actor=self._actor,
        )
        self.acknowledged.append(issue.issue_id)
        return await self._advance(self._lines.acknowledged())

    async def _skip(self, said: str) -> Reply:
        """Leave this note unacknowledged; the escalation ladder takes it from here."""
        return await self._advance(said)

    async def _advance(self, said: str) -> Reply:
        self._safety.pop(0)
        if self._safety:
            return await self._present(said)
        return await self._finish(said)

    async def _finish(self, prefix: str) -> Reply:
        self.stage = Stage.DONE
        parts = [prefix]
        if self._others:
            parts.append(self._lines.other_notes(len(self._others)))
            for issue in self._others:
                note = self.log.state.latest_note(issue)
                rendering = await self.renderer.ensure(self.log, note, self.language)
                parts.append(rendering.text)
        parts.append(self._lines.brief_done())
        return Reply(" ".join(p for p in parts if p), self.language, "none", end=True)

    async def _answer_question(self, text: str) -> Reply:
        answer = await memory.answer(
            self.log,
            self.recaller,
            self.machine_id,
            self.person_id,
            self.session_id,
            text,
            self.language,
        )
        return self._ask(f"{answer} {self._question}")

    def _retry(self) -> Reply:
        self._retries += 1
        if self._retries > MAX_RETRIES:
            self.stage = Stage.DONE
            return Reply(self._lines.briefing_giving_up(), self.language, "none", end=True)
        return self._ask(f"{self._lines.not_heard()} {self._question}")

    def _ask(self, text: str) -> Reply:
        return Reply(text, self.language, expects="short", show=self.snapshot())


def _is_question(text: str) -> bool:
    """A question about the machine's past, to answer from its records. Needs a clear signal,
    so a long answer to "got it?" is never mistaken for one."""
    return asks_history(text) or "?" in text
