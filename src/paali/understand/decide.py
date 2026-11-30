"""Closed questions: the keyword fast path first, then Jev (TypeSafe) for what it cannot place.

The question is the output field's description, so Jev judges exactly what was asked. Jev
returns a calibrated confidence per option; an answer below the bar is UNCLEAR and Paali asks
again. Anything that acknowledges a safety note or takes an escalation needs the higher bar.
A Jev error is UNCLEAR, never a guess.
"""

import logging
import os
from dataclasses import dataclass
from typing import Literal, Protocol

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

from pydantic import BaseModel, Field
from pydantic_ai import Agent
from pydantic_ai.models.typesafe import TypeSafeModel
from pydantic_ai.providers.typesafe import TypeSafeProvider

from paali.language.replies import IssueUpdate, Reply, issue_update, yes_no
from paali.settings import Settings

logger = logging.getLogger(__name__)

Source = Literal["keywords", "jev", "fallback"]


@dataclass(frozen=True)
class YesNo:
    reply: Reply
    confidence: float
    source: Source


@dataclass(frozen=True)
class Update:
    update: IssueUpdate
    confidence: float
    source: Source


class Decides(Protocol):
    async def yes_no(self, said: str, reply: str, safety: bool = False) -> YesNo: ...

    async def issue_update(self, said: str, reply: str) -> Update: ...


class _YesNoGuess(BaseModel):
    reply: Literal["yes", "no", "unclear"] = Field(
        description=(
            "A voice assistant on a factory floor in India read something out and asked a "
            "yes/no question (is this right, understood, will you take it). The person may "
            "answer in Hindi, Tamil, English or a mix. Is the answer yes (agreeing, "
            "confirming, understood, will take it), no (disagreeing, correcting, refusing), "
            "or unclear (unrelated, a question, or inaudible)?"
        )
    )


class _UpdateGuess(BaseModel):
    update: Literal["same", "changed", "fixed", "unclear"] = Field(
        description=(
            "A voice assistant told a factory operator about an open problem on a machine and "
            "asked whether it is still the same, has changed, or is fixed. The operator may "
            "answer in Hindi, Tamil, English or a mix. Is the answer same (no change, still "
            "like that), changed (describes a different state, a new limit or new work), "
            "fixed (repaired, replaced, resolved), or unclear?"
        )
    )


class Decider:
    def __init__(self, settings: Settings) -> None:
        self._bar = settings.jev_bar
        self._safety_bar = settings.jev_safety_bar
        self._model: TypeSafeModel | None = None
        key = settings.typesafe_api_key.get_secret_value()
        if key:
            self._model = TypeSafeModel(settings.jev_model, provider=TypeSafeProvider(api_key=key))

    async def yes_no(self, said: str, reply: str, safety: bool = False) -> YesNo:
        quick = yes_no(reply)
        if quick is not None:
            return YesNo(quick, 1.0, "keywords")
        guess = await self._ask(_YesNoGuess, said, reply, "reply")
        if guess is None:
            return YesNo(Reply.UNCLEAR, 0.0, "fallback")
        value, confidence = guess
        bar = self._safety_bar if safety else self._bar
        return YesNo(Reply(value) if confidence >= bar else Reply.UNCLEAR, confidence, "jev")

    async def issue_update(self, said: str, reply: str) -> Update:
        quick = issue_update(reply)
        if quick is not None:
            return Update(quick, 1.0, "keywords")
        guess = await self._ask(_UpdateGuess, said, reply, "update")
        if guess is None:
            return Update(IssueUpdate.UNCLEAR, 0.0, "fallback")
        value, confidence = guess
        update = IssueUpdate(value) if confidence >= self._bar else IssueUpdate.UNCLEAR
        return Update(update, confidence, "jev")

    async def _ask(
        self, output: type[BaseModel], said: str, reply: str, field: str
    ) -> tuple[str, float] | None:
        if self._model is None:
            return None
        try:
            result = await Agent(self._model, output_type=output).run(
                f"Assistant: {said}\nPerson: {reply}"
            )
        except Exception as error:  # any Jev failure means we ask again, never guess
            logger.warning("jev_failed: %s", type(error).__name__)
            return None
        details = result.response.provider_details or {}
        confidence = float((details.get("confidence") or {}).get(field, 0.0))
        return str(getattr(result.output, field)), confidence
