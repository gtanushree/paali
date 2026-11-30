"""The escalation call: Paali phones a supervisor (or the plant head) about safety notes that
the incoming shift has not acknowledged.

One sentence on who is calling and why, then each machine, its risk, its limit, who logged
it and when, then one closed question. Yes takes it: the ladder stops. No sends it to the
next rung at once. Two unclear answers end the call; the ladder retries.
"""

from dataclasses import dataclass, field
from typing import Any

from paali.conversation.base import Reply
from paali.domain.events import (
    EscalationCallOutcome,
    EscalationDeclined,
    EscalationTaken,
    UtteranceHeard,
)
from paali.domain.model import Language
from paali.language import lines_for
from paali.language.lines import Lines
from paali.language.replies import Reply as Said
from paali.language.replies import Request, request
from paali.log.plantlog import PlantLog
from paali.render.note import Renderer, view_of
from paali.understand.decide import Decides
from paali.views.plant import Call

MAX_UNCLEAR = 1


@dataclass
class EscalationCall:
    log: PlantLog
    decider: Decides
    renderer: Renderer
    call_id: str
    outcome: str | None = None  # taken, declined, unclear
    _issue_ids: list[str] = field(default_factory=lambda: [])
    _question: str = ""
    _items: str = ""
    _unclear: int = 0
    _done: bool = False

    @property
    def _call(self) -> Call:
        return self.log.state.calls[self.call_id]

    @property
    def person_id(self) -> str:
        return self._call.person_id

    @property
    def language(self) -> Language:
        return self.log.state.people[self.person_id].language

    @property
    def _lines(self) -> Lines:
        return lines_for(self.language)

    def _still_open(self) -> list[str]:
        state, call = self.log.state, self._call
        return [
            i
            for i in call.issue_ids
            if (i, call.shift_id) not in state.acks
            and (i, call.shift_id) not in state.taken
            and state.issues[i].is_open
        ]

    async def opening(self) -> Reply:
        await self.log.record(
            EscalationCallOutcome(call_id=self.call_id, outcome="answered"),
            actor="agent:escalation",
        )
        state = self.log.state
        self._issue_ids = self._still_open()
        intro = self._lines.call_intro(state.plant.name)
        if not self._issue_ids:
            self._done = True
            return Reply(
                f"{intro} {self._lines.call_already_handled()}", self.language, "none", True
            )
        shift_name = self._call.shift_id.rsplit("-", 1)[-1]
        items: list[str] = []
        for issue_id in self._issue_ids:
            note = state.latest_note(state.issues[issue_id])
            rendering = await self.renderer.ensure(self.log, note, self.language)
            items.append(
                self._lines.call_item(
                    view_of(state, note, self.language, rendering.phrases), shift_name
                )
            )
        self._question = self._lines.call_ask()
        self._items = " ".join(items)
        return Reply(
            " ".join([intro, *items, self._question]), self.language, "short", show=self.snapshot()
        )

    async def hear(self, text: str, audio_hash: str | None = None) -> Reply:
        text = text.strip()
        if self._done:
            return Reply("", self.language, "none", end=True)
        if text:
            await self.log.record(
                UtteranceHeard(
                    session_id=self.call_id,
                    machine_id=None,
                    speaker=self.person_id,
                    text=text,
                    audio_hash=audio_hash,
                ),
                actor=f"person:{self.person_id}",
            )
        if request(text) == Request.REPEAT:
            return Reply(
                f"{self._items} {self._question}", self.language, "short", show=self.snapshot()
            )
        decision = await self.decider.yes_no(self._question, text, safety=True)
        call = self._call
        if decision.reply == Said.YES:
            for issue_id in self._still_open():
                await self.log.record(
                    EscalationTaken(
                        issue_id=issue_id,
                        shift_id=call.shift_id,
                        person_id=self.person_id,
                        call_id=self.call_id,
                        heard=text,
                    ),
                    actor=f"person:{self.person_id}",
                )
            return self._end("taken", self._lines.call_taken())
        if decision.reply == Said.NO:
            for issue_id in self._still_open():
                await self.log.record(
                    EscalationDeclined(
                        issue_id=issue_id,
                        shift_id=call.shift_id,
                        person_id=self.person_id,
                        call_id=self.call_id,
                        heard=text,
                    ),
                    actor=f"person:{self.person_id}",
                )
            return self._end("declined", self._lines.call_declined())
        self._unclear += 1
        if self._unclear > MAX_UNCLEAR:
            return self._end("unclear", self._lines.call_goodbye_unclear())
        return Reply(self._lines.call_unclear(), self.language, "short", show=self.snapshot())

    async def close(self, reason: str) -> None:
        self._done = True

    def snapshot(self) -> dict[str, Any]:
        return {"flow": "escalation_call", "call_id": self.call_id, "outcome": self.outcome}

    def _end(self, outcome: str, text: str) -> Reply:
        self.outcome, self._done = outcome, True
        return Reply(text, self.language, "none", end=True, show=self.snapshot())
