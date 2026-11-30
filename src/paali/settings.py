"""Every setting in one place, read from the environment and `.env`."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", ".env.local"), extra="ignore")

    # LiveKit
    livekit_url: str = ""
    livekit_api_key: SecretStr = SecretStr("")
    livekit_api_secret: SecretStr = SecretStr("")
    agent_name: str = "paali"
    # Outbound SIP trunk; without it escalation calls ring only in the browser demo.
    sip_outbound_trunk_id: str = ""
    # Comma-separated E.164 numbers that may ring. Empty means no real phone ever rings.
    dial_allowlist: str = ""
    # Production only: dial any registered escalation contact, not just the allowlist.
    dial_any_number: bool = False
    # Demo plants that may ring a real phone (comma-separated plant ids), e.g. for the video.
    # Every other demo plant rings only in the browser. The allowlist still applies.
    dial_sandbox_plants: str = ""

    def dials_sandbox(self, plant_id: str) -> bool:
        return plant_id in {p.strip() for p in self.dial_sandbox_plants.split(",") if p.strip()}

    # Speech
    sarvam_api_key: SecretStr = SecretStr("")
    cartesia_api_key: SecretStr = SecretStr("")
    stt_model: str = "saaras:v4"
    tts_model: str = "sonic-3.6-2026-08-27"
    # Paali's own voice: Cartesia "Meera" for Hindi and English (one person across both), "Kavya"
    # for Tamil, both warm everyday voices; Sarvam Bulbul "priya" is the fallback in every language.
    tts_voice_hi: str = "a81fccdc-5595-4dfc-ae76-4de6a515b8a2"
    tts_voice_en: str = "a81fccdc-5595-4dfc-ae76-4de6a515b8a2"
    tts_voice_ta: str = "25d2c432-139c-4035-bfd6-9baaabcdd006"
    tts_fallback_speaker: str = "priya"
    # LiveKit voice isolation for browser and app callers. Phone callers: off until an A/B
    # on real calls shows the telephony filter does not swallow speech.
    browser_noise_cancellation: bool = True
    telephony_noise_cancellation: bool = False

    # Understanding
    sarvam_base_url: str = "https://api.sarvam.ai"
    extract_model: str = "sarvam-105b-conversations"
    translate_model: str = "mayura:v1"
    typesafe_api_key: SecretStr = SecretStr("")
    jev_model: str = "jev-latest"
    jev_bar: float = Field(default=0.8, ge=0, le=1)
    # Answers that acknowledge a safety note or take an escalation need a clearer yes.
    jev_safety_bar: float = Field(default=0.9, ge=0, le=1)
    anthropic_api_key: SecretStr = SecretStr("")
    review_model: str = "claude-opus-5-5"
    # English subtitles for people watching a session (viewers only, never the record).
    subtitle_model: str = "claude-haiku-5-5"

    # Server
    host: str = "0.0.0.0"
    port: int = 8080
    public_livekit_url: str = ""
    session_secret: SecretStr = SecretStr("dev-only-change-me")
    # Opens the console of a real (non-sandbox) plant until device enrolment replaces it.
    console_token: SecretStr = SecretStr("")
    # Try-it sandboxes per address per hour, and how long a sandbox lives.
    sandboxes_per_hour: int = 30
    sandbox_hours: int = 2
    allowed_origins: str = "http://127.0.0.1:8080,http://localhost:8080"
    scheduler_interval_s: float = 5.0

    # Storage
    db_path: Path = Field(default=Path("data/paali.db"), alias="PAALI_DB_PATH")
    audio_dir: Path = Field(default=Path("data/audio"), alias="PAALI_AUDIO_DIR")

    def voice_ready(self) -> bool:
        """Push-to-talk and calls need LiveKit; everything else runs without any keys."""
        return all(
            (
                self.livekit_url,
                self.livekit_api_key.get_secret_value(),
                self.livekit_api_secret.get_secret_value(),
            )
        )

    def may_dial(self, phone: str) -> bool:
        return self.dial_any_number or phone in self.allowlist()

    def allowlist(self) -> set[str]:
        return {n.strip() for n in self.dial_allowlist.split(",") if n.strip()}

    def origins(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
