"""The keyword fast path: short, plain replies settled from word lists before any model.

Most turns at a read-back are one word ("हाँ", "சரி", "no"). Answering those from a list costs
nothing; only a reply these lists cannot place goes to Jev. The lists cover Hindi (Devanagari
and romanised), Tamil and English, since operators code-mix freely.
"""

import re
from enum import StrEnum


class Reply(StrEnum):
    YES = "yes"
    NO = "no"
    UNCLEAR = "unclear"


class IssueUpdate(StrEnum):
    SAME = "same"
    CHANGED = "changed"
    FIXED = "fixed"
    UNCLEAR = "unclear"


class Request(StrEnum):
    REPEAT = "repeat"
    ORIGINAL = "original"


_YES = {
    "haan",
    "han",
    "haa",
    "ha",
    "haanji",
    "hanji",
    "ji",
    "jee",
    "sahi",
    "theek",
    "thik",
    "bilkul",
    "samajh",
    "samjha",
    "samjhi",
    "हाँ",
    "हां",
    "हा",
    "जी",
    "सही",
    "ठीक",
    "बिल्कुल",
    "हाँजी",
    "हांजी",
    "समझ",
    "समझा",
    "समझी",
    "समझ गया",
    "समझ गई",
    "ஆமா",
    "ஆமாம்",
    "ஆம்",
    "சரி",
    "புரிஞ்சது",
    "புரிந்தது",
    "புரிஞ்சுது",
    "ஓகே",
    "சரிதான்",
    "yes",
    "yeah",
    "yep",
    "right",
    "correct",
    "ok",
    "okay",
    "understood",
    "sure",
    "got it",
}
_NO = {
    "nahi",
    "nahin",
    "na",
    "galat",
    "नहीं",
    "नही",
    "ना",
    "गलत",
    "ग़लत",
    "இல்லை",
    "இல்ல",
    "தப்பு",
    "தவறு",
    "வேண்டாம்",
    "முடியாது",
    "no",
    "nope",
    "wrong",
    "not",
}
_NOTHING_MORE = {
    "bas",
    "kuch nahi",
    "aur kuch nahi",
    "sab theek",
    "बस",
    "कुछ नहीं",
    "और कुछ नहीं",
    "सब ठीक",
    "कुछ नहीं है",
    "அவ்வளவுதான்",
    "வேற ஒன்னும் இல்லை",
    "ஒன்றும் இல்லை",
    "எதுவும் இல்லை",
    "nothing",
    "that's all",
    "thats all",
    "nothing else",
    "no issues",
    "all good",
}
_SAME = {
    "waisa hi",
    "vaisa hi",
    "wahi",
    "same",
    "abhi bhi",
    "ab bhi",
    "वैसा ही",
    "वही",
    "वैसे ही",
    "अभी भी",
    "अब भी",
    "அப்படியே",
    "அதே",
    "இன்னும்",
    "still",
    "no change",
    "unchanged",
}
_FIXED = {
    "theek ho gaya",
    "thik ho gaya",
    "badal diya",
    "fix ho gaya",
    "sahi ho gaya",
    "ठीक हो गया",
    "बदल दिया",
    "सही हो गया",
    "फिक्स हो गया",
    "बन गया",
    "சரியாகிவிட்டது",
    "சரி ஆயிடுச்சு",
    "சரியாயிடுச்சு",
    "மாத்திட்டோம்",
    "மாற்றிவிட்டோம்",
    "fixed",
    "repaired",
    "replaced",
    "resolved",
    "sorted",
}
_REPEAT = {"dobara", "phir se", "fir se", "दोबारा", "फिर से", "மீண்டும்", "திரும்ப", "again", "repeat"}
_ORIGINAL = {"original", "asli", "ओरिजिनल", "असली", "ஒரிஜினல்", "அசல்"}

# A reply longer than this is not a bare yes or no; it probably carries content.
SHORT_REPLY = 4
_PUNCT = re.compile(r"[.,!?।;:\"'“”()\-]+")


def normalise(text: str) -> str:
    return " ".join(_PUNCT.sub(" ", text.lower()).split())


def words(text: str) -> list[str]:
    return normalise(text).split()


def _has(text: str, vocabulary: set[str]) -> bool:
    norm = f" {normalise(text)} "
    return any(f" {term} " in norm for term in vocabulary)


def yes_no(text: str) -> Reply | None:
    """YES or NO when the reply is plainly one of them; None when unsure."""
    if not text.strip() or len(words(text)) > SHORT_REPLY:
        return None
    yes, no = _has(text, _YES), _has(text, _NO)
    if yes and not no:
        return Reply.YES
    if no and not yes:
        return Reply.NO
    return None


def nothing_more(text: str) -> bool:
    """ "Bas", "that's all": the speaker has nothing (more) to hand over."""
    if len(words(text)) > 6:
        return False
    return _has(text, _NOTHING_MORE) or yes_no(text) == Reply.NO


def issue_update(text: str) -> IssueUpdate | None:
    """Same / fixed from keywords; "changed" always needs the content, so it is never guessed."""
    if len(words(text)) > 8:
        return None
    if _has(text, _FIXED):
        return IssueUpdate.FIXED
    if _has(text, _SAME) or yes_no(text) == Reply.YES:
        return IssueUpdate.SAME
    return None


def request(text: str) -> Request | None:
    if len(words(text)) > 5:
        return None
    if _has(text, _ORIGINAL):
        return Request.ORIGINAL
    if _has(text, _REPEAT):
        return Request.REPEAT
    return None


_HISTORY = {
    "pichhli baar",
    "pichli baar",
    "pehle kab",
    "पिछली बार",
    "पहले कब",
    "पिछले बार",
    "கடைசியா",
    "கடைசியாக",
    "முன்னாடி எப்போ",
    "last time",
    "previously",
    "before this",
}


def asks_history(text: str) -> bool:
    """A question about the machine's past ("pichhli baar kab hua tha?")."""
    return _has(text, _HISTORY)


_ADVICE = {
    "kya karu",
    "kya karun",
    "kya karoon",
    "kaise theek",
    "kaise thik",
    "kaise sahi",
    "क्या करूँ",
    "क्या करूं",
    "कैसे ठीक",
    "कैसे सही",
    "क्या करना चाहिए",
    "என்ன பண்ணணும்",
    "எப்படி சரி",
    "என்ன செய்யணும்",
    "எப்படி ரிப்பேர்",
    "what should i do",
    "how do i fix",
    "how to fix",
    "how can i fix",
    "how do i repair",
}


def asks_advice(text: str) -> bool:
    """ "How do I fix it?": Paali never gives repair advice; it says who to ask instead."""
    return _has(text, _ADVICE)
