"""English subtitles for the people watching a session: judges, a supervisor's screen.

Viewers only: a subtitle never reaches the record, the read-back or a note's renderings. Claude
Haiku writes them (about a second, after the line is said, so the voice never waits); it is
told the floor's machine names so "ஸ்டென்டர்" stays "stenter". Sarvam's translator is the
fallback.
"""

import logging

from anthropic import AsyncAnthropic
from pydantic import BaseModel

from paali.domain.model import Language
from paali.settings import Settings
from paali.understand.translate import SarvamTranslator

logger = logging.getLogger(__name__)

SYSTEM = """You write English subtitles for a voice assistant called Paali on an Indian factory
floor, and for the operators who talk to it in Hindi or Tamil. Translate the line into plain,
natural spoken English. Keep every number, unit and person's name exactly. These machines are
on this floor; keep their English names: {machines}."""


class _Subtitle(BaseModel):
    subtitle: str


class Subtitles:
    def __init__(self, settings: Settings, machines: list[str]) -> None:
        key = settings.anthropic_api_key.get_secret_value()
        self._claude = AsyncAnthropic(api_key=key) if key else None
        self._model = settings.subtitle_model
        self._fallback = SarvamTranslator(settings)
        self._system = SYSTEM.format(machines=", ".join(machines))

    async def english(self, text: str, language: Language) -> str | None:
        if language == Language.ENGLISH or not text.strip():
            return None
        if self._claude is not None:
            try:
                response = await self._claude.messages.parse(
                    model=self._model,
                    max_tokens=300,
                    system=self._system,
                    messages=[{"role": "user", "content": text}],
                    output_format=_Subtitle,
                )
                if response.parsed_output is not None:
                    return response.parsed_output.subtitle.strip()
            except Exception as error:
                logger.warning("subtitle_failed: %s", type(error).__name__)
        return await self._fallback.translate(text, language, Language.ENGLISH)
