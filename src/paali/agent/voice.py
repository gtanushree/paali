"""Ears and voice per language: Sarvam realtime STT; Cartesia Sonic, Sarvam Bulbul behind it."""

from dataclasses import replace
from typing import Any

from livekit.agents import tts
from livekit.plugins import cartesia, sarvam

from paali.domain.model import Language
from paali.language.glossary import GLOSSARY
from paali.settings import Settings

# Both voices run at the same rate so a failover needs no resampling.
SAMPLE_RATE = 24000


class PushToTalkSTT(sarvam.STTRealtime):
    """Sarvam realtime STT in manual endpointing, declared as flushable.

    The plugin sends `speech_end` when the stream is flushed, which makes Sarvam return the
    final transcript at once, but it does not declare the capability. Without it LiveKit
    pads two seconds of silence on release and then waits out its transcript timeout:
    measured at about eleven seconds a turn before this, on every turn.
    """

    def __init__(self, **options: Any) -> None:
        super().__init__(endpointing="manual", **options)
        self._capabilities = replace(self._capabilities, manual_flush=True)


def keyterms(language: Language, machine_names: list[str]) -> list[str]:
    """The plant's own words, to bias recognition: machine names and safety-glossary terms.

    Sarvam advises about ten terms; misheard part names ("फेयरिंग" for "बेयरिंग") are what this
    fixes, so the glossary's first rendering of each part comes first.
    """
    terms = [renderings[language][0] for renderings in GLOSSARY.values()]
    return list(dict.fromkeys([*machine_names, *terms]))[:20]


def build_stt(
    settings: Settings, language: Language, push_to_talk: bool, terms: list[str] | None = None
) -> sarvam.STTRealtime:
    """Push-to-talk turns end on the button (flush); phone turns end on Sarvam's VAD."""
    common: dict[str, Any] = {
        "model": settings.stt_model,
        "language": language.bcp47,
        "mode": "codemix",
        "stream_type": "fast",
        "keyterms": terms or None,
        "api_key": settings.sarvam_api_key.get_secret_value(),
    }
    if push_to_talk:
        return PushToTalkSTT(**common)
    return sarvam.STTRealtime(endpointing="vad", vad_min_silence_ms=350, **common)


def voice_id(settings: Settings, language: Language) -> str:
    return {
        Language.HINDI: settings.tts_voice_hi,
        Language.TAMIL: settings.tts_voice_ta,
        Language.ENGLISH: settings.tts_voice_en,
    }[language]


def build_tts(settings: Settings, language: Language) -> tts.TTS[Any]:
    primary = cartesia.TTS(
        model=settings.tts_model,
        voice=voice_id(settings, language),
        language=language.value,
        sample_rate=SAMPLE_RATE,
        word_timestamps=False,
        api_key=settings.cartesia_api_key.get_secret_value(),
    )
    fallback = sarvam.TTS(
        target_language_code=language.bcp47,
        model="bulbul:v3",
        speaker=settings.tts_fallback_speaker,
        speech_sample_rate=SAMPLE_RATE,
        api_key=settings.sarvam_api_key.get_secret_value(),
    )
    return tts.FallbackAdapter([primary, fallback], sample_rate=SAMPLE_RATE)
