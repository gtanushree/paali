"""What every conversation gives the voice agent: a line to say, and what comes next.

Conversations are plain state machines: text in, `Reply` out, events appended to the log.
No audio, network or LiveKit code lives here, so each one is driven end to end in tests and
by the simulator. Reply text is marked (language/marks.py); the agent renders it for speech,
the screen renders it for display.
"""

from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

from paali.domain.model import Language

Expect = Literal["speech", "short", "none"]


@dataclass(frozen=True)
class Reply:
    text: str
    language: Language
    expects: Expect = "speech"
    end: bool = False
    # Recordings to play before the text (an operator's original words), by audio hash.
    play: tuple[str, ...] = ()
    # What the screen shows next to the line (stage, draft fields, ...). Never spoken.
    show: dict[str, Any] = field(default_factory=lambda: {})


class Conversation(Protocol):
    @property
    def language(self) -> Language: ...

    async def opening(self) -> Reply: ...

    async def hear(self, text: str, audio_hash: str | None = None) -> Reply: ...

    async def close(self, reason: str) -> None:
        """The session ended (hang-up, idle, error). Record whatever is left unfinished."""
        ...

    def snapshot(self) -> dict[str, Any]: ...


# Re-asks for an empty or unusable turn before Paali stops and saves what it has.
MAX_RETRIES = 2
