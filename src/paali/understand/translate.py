"""Short phrases from one Indian language to another, through Sarvam's translation API.

Only free-text phrases (problem, action, pending) are ever translated; everything that
carries a safety decision is rendered from templates. `code-mixed` mode is used because it
kept meaning in our checks where `modern-colloquial` changed a tense ("tape was put on"
became "tape needs putting on"). Every result is then glossary-checked and reviewed.
"""

import logging
from typing import Protocol

import httpx

from paali.domain.model import Language
from paali.settings import Settings

logger = logging.getLogger(__name__)


class Translates(Protocol):
    async def translate(self, text: str, source: Language, target: Language) -> str | None: ...


class SarvamTranslator:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self._url = f"{settings.sarvam_base_url}/translate"
        self._key = settings.sarvam_api_key.get_secret_value()
        self._model = settings.translate_model
        self._client = client or httpx.AsyncClient(timeout=15.0)

    async def translate(self, text: str, source: Language, target: Language) -> str | None:
        """The translation, or None if the service failed (the caller falls back to templates)."""
        if source == target:
            return text
        try:
            response = await self._client.post(
                self._url,
                headers={"api-subscription-key": self._key},
                json={
                    "input": text,
                    "source_language_code": source.bcp47,
                    "target_language_code": target.bcp47,
                    "model": self._model,
                    "mode": "code-mixed",
                    "numerals_format": "international",
                },
            )
            response.raise_for_status()
            translated = response.json().get("translated_text")
        except (httpx.HTTPError, ValueError) as error:
            logger.warning("translate_failed: %s", type(error).__name__)
            return None
        return translated.strip() if isinstance(translated, str) and translated.strip() else None
