"""Sarvam clients: the OpenAI-compatible chat API, and the translation API."""

from openai import AsyncOpenAI

from paali.settings import Settings


def chat_client(settings: Settings) -> AsyncOpenAI:
    """Sarvam's chat API speaks the OpenAI shape; it authenticates by its own header."""
    key = settings.sarvam_api_key.get_secret_value()
    return AsyncOpenAI(
        base_url=f"{settings.sarvam_base_url}/v1",
        api_key=key,
        default_headers={"api-subscription-key": key},
        timeout=10.0,
        max_retries=1,
    )
