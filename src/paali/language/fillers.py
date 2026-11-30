"""Short spoken acknowledgements, said the moment a free-speech turn ends.

Pulling fields out of a sentence takes about a second. A person would say "अच्छा…" while they
think; Paali does the same, so the pause sounds like listening rather than lag. Fillers are
only used on turns where the operator described something, never after a yes or a no, and
never the same one twice in a row.
"""

import random

from paali.domain.model import Language

FILLERS: dict[Language, tuple[str, ...]] = {
    Language.HINDI: ("अच्छा…", "हम्म, ठीक है…", "जी, समझ रही हूँ…", "अच्छा, एक सेकंड…"),
    Language.TAMIL: ("சரி…", "ம்ம், சரி…", "புரியுது…", "சரி, ஒரு நொடி…"),
    Language.ENGLISH: ("Okay…", "Right…", "Got it, one moment…", "Mm-hm…"),
}


class Fillers:
    def __init__(self, language: Language, rng: random.Random | None = None) -> None:
        self._options = FILLERS[language]
        self._rng = rng or random.Random()
        self._last: str | None = None

    def next(self) -> str:
        choices = [f for f in self._options if f != self._last] or list(self._options)
        self._last = self._rng.choice(choices)
        return self._last
