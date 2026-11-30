"""The class of a note, set by rules. Rules can only raise a class; nothing here lowers one.

safety_critical: any hazard; running on a temporary fix or under a limit; a safety word in
the transcript. pending: work still to do. info: everything else. The after-call review may
raise a class further; only a named supervisor, with a reason, lowers one.
"""

from paali.domain.model import NONE_SAID, MachineState, NoteClass, NoteFields
from paali.language.replies import words

# Words that make a note safety-critical whatever the model extracted. Deliberately broad:
# a false alarm costs one acknowledgement; a miss can cost a hand. Words of four letters or
# more also match as a prefix ("temporarily", "லீக்கு"); shorter ones only as a whole word.
SAFETY_WORDS = (
    "guard",
    "interlock",
    "bypass",
    "leak",
    "spark",
    "shock",
    "current",
    "fire",
    "smoke",
    "burn",
    "gas",
    "jugaad",
    "temporary",
    "overheat",
    "garam",
    "गार्ड",
    "इंटरलॉक",
    "बाईपास",
    "लीक",
    "रिस",
    "चिंगारी",
    "करंट",
    "झटका",
    "आग",
    "धुआं",
    "धुआँ",
    "गैस",
    "जुगाड़",
    "टेम्परेरी",
    "गरम",
    "கார்டு",
    "இன்டர்லாக்",
    "கசிவு",
    "தீப்பொறி",
    "ஷாக்",
    "கரண்ட்",
    "தீ",
    "புகை",
    "தற்காலிக",
    "சூடு",
)


def _matches(token: str, word: str) -> bool:
    return token == word or (len(word) >= 4 and token.startswith(word))


def safety_words(transcript: str) -> list[str]:
    tokens = words(transcript)
    return [w for w in SAFETY_WORDS if any(_matches(token, w) for token in tokens)]


def classify(fields: NoteFields, transcript: str) -> tuple[NoteClass, tuple[str, ...]]:
    reasons: list[str] = []
    if fields.hazards:
        reasons.append("hazard: " + ", ".join(h.value for h in fields.hazards))
    if fields.limit is not None:
        reasons.append("running under a limit")
    if fields.state == MachineState.RUNNING_RESTRICTED:
        reasons.append("running restricted")
    if found := safety_words(transcript):
        reasons.append("safety word: " + ", ".join(found))
    if reasons:
        return NoteClass.SAFETY_CRITICAL, tuple(reasons)
    if fields.pending not in (None, NONE_SAID):
        return NoteClass.PENDING, ("work pending",)
    return NoteClass.INFO, ()
