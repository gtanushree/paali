"""After the call: Claude checks each saved note, and each translation of it.

Off the live path on purpose: it takes seconds, and the next shift is usually hours away.
A problem never edits a note. It appends `note.reviewed` (needs_review), and may raise the
note's class; the original, what the operator confirmed, and why it was flagged all stay in
the log.
"""

import logging
from typing import Literal, Protocol

from anthropic import AsyncAnthropic
from pydantic import BaseModel, Field

from paali.domain.model import NoteClass, NoteFields
from paali.settings import Settings

logger = logging.getLogger(__name__)

MAX_TOKENS = 4000

NOTE_SYSTEM = """You audit shift handover notes recorded by voice in Indian factories. An
operator spoke at a machine in Hindi, Tamil or English (often mixed). A voice assistant
extracted a note, read it back, and the operator confirmed it (or ran out of corrections).
Check the saved note against the full transcript.

A field is wrong if the operator said something different, including in a later correction.
A field the operator never mentioned is fine when empty. Be strict about numbers and limits,
the machine's state, and hazards: the next shift will run the machine on this note.
class_too_low is true if the transcript describes something unsafe (a bypassed guard or
interlock, a leak, overheating, an electrical fault, a temporary fix, a fire risk, work under
a permit) but the note's class is not safety_critical."""

RENDER_SYSTEM = """You check translations of shift handover notes between Indian languages.
The note was spoken in one language and rendered into another for the next shift. Say whether
the rendering means the same as the source: same problem, same action and its tense (done vs
to be done), same machine state, same numbers and limits, same pending work. Code-mixed words
(English words in Latin script) are fine when the meaning holds."""


class NoteVerdict(BaseModel):
    verdict: Literal["verified", "needs_review"]
    problems: list[str] = Field(description="Each mismatch in one short English sentence.")
    class_too_low: bool
    summary: str = Field(description="One sentence for the supervisor, in English.")


class RenderVerdict(BaseModel):
    faithful: bool
    problems: list[str] = Field(description="Each change of meaning in one short sentence.")


class Reviews(Protocol):
    async def check_note(
        self, transcript: list[str], fields: NoteFields, note_class: NoteClass
    ) -> NoteVerdict: ...

    async def check_rendering(
        self, source: str, source_lang: str, rendering: str, target_lang: str
    ) -> RenderVerdict: ...


class Reviewer:
    def __init__(self, settings: Settings, client: AsyncAnthropic | None = None) -> None:
        self._client = client or AsyncAnthropic(
            api_key=settings.anthropic_api_key.get_secret_value()
        )
        self._model = settings.review_model

    @property
    def name(self) -> str:
        return self._model

    async def check_note(
        self, transcript: list[str], fields: NoteFields, note_class: NoteClass
    ) -> NoteVerdict:
        lines = "\n".join(transcript)
        response = await self._client.messages.parse(
            model=self._model,
            max_tokens=MAX_TOKENS,
            system=NOTE_SYSTEM,
            output_config={"effort": "low"},
            messages=[
                {
                    "role": "user",
                    "content": (
                        f"<transcript>\n{lines}\n</transcript>\n\n"
                        f'<saved_note class="{note_class.label}">\n'
                        f"{fields.model_dump_json(exclude_none=True)}\n</saved_note>"
                    ),
                }
            ],
            output_format=NoteVerdict,
        )
        if response.stop_reason == "refusal" or response.parsed_output is None:
            logger.warning("review_no_verdict: %s", response.stop_reason)
            return NoteVerdict(
                verdict="needs_review",
                problems=[],
                class_too_low=False,
                summary="The automatic check gave no verdict; review by hand.",
            )
        return response.parsed_output

    async def check_rendering(
        self, source: str, source_lang: str, rendering: str, target_lang: str
    ) -> RenderVerdict:
        response = await self._client.messages.parse(
            model=self._model,
            max_tokens=MAX_TOKENS,
            system=RENDER_SYSTEM,
            output_config={"effort": "low"},
            messages=[
                {
                    "role": "user",
                    "content": (
                        f'<source lang="{source_lang}">\n{source}\n</source>\n\n'
                        f'<rendering lang="{target_lang}">\n{rendering}\n</rendering>'
                    ),
                }
            ],
            output_format=RenderVerdict,
        )
        if response.stop_reason == "refusal" or response.parsed_output is None:
            return RenderVerdict(faithful=False, problems=["The automatic check gave no verdict."])
        return response.parsed_output
