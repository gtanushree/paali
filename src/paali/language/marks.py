"""Marked text: templates mark numbers, quantities, times and dates instead of writing them.

A marked line is rendered twice: for the voice (numbers as words, "साठ प्रतिशत") and for the
screen (digits, "60%"). The value inside a mark always comes from stored data, so the
number a person hears is the number that was recorded.
"""

import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

from paali.domain.model import Language, Unit
from paali.language.numbers import say_number

_MARK = re.compile(r"⟨(n|q|t|d):([^⟩]*)⟩")

_UNIT_SPOKEN: dict[Unit, dict[Language, str]] = {
    Unit.PERCENT: {Language.HINDI: "प्रतिशत", Language.TAMIL: "சதவீதம்", Language.ENGLISH: "percent"},
    Unit.CELSIUS: {Language.HINDI: "डिग्री", Language.TAMIL: "டிகிரி", Language.ENGLISH: "degrees"},
    Unit.BAR: {Language.HINDI: "बार", Language.TAMIL: "பார்", Language.ENGLISH: "bar"},
    Unit.RPM: {Language.HINDI: "आर पी एम", Language.TAMIL: "ஆர் பி எம்", Language.ENGLISH: "RPM"},
    Unit.KG: {Language.HINDI: "किलो", Language.TAMIL: "கிலோ", Language.ENGLISH: "kilos"},
    Unit.AMP: {Language.HINDI: "एम्पियर", Language.TAMIL: "ஆம்பியர்", Language.ENGLISH: "amps"},
    Unit.NONE: {Language.HINDI: "", Language.TAMIL: "", Language.ENGLISH: ""},
}
_UNIT_SHOWN = {
    Unit.PERCENT: "%",
    Unit.CELSIUS: " °C",
    Unit.BAR: " bar",
    Unit.RPM: " rpm",
    Unit.KG: " kg",
    Unit.AMP: " A",
    Unit.NONE: "",
}
_MONTHS = {
    Language.HINDI: "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर",
    Language.TAMIL: "ஜனவரி பிப்ரவரி மார்ச் ஏப்ரல் மே ஜூன் ஜூலை ஆகஸ்ட் செப்டம்பர் அக்டோபர் நவம்பர் டிசம்பர்",
    Language.ENGLISH: "January February March April May June July August September October "
    "November December",
}


def n(value: float) -> str:
    return f"⟨n:{_fmt(value)}⟩"


def q(value: float, unit: Unit) -> str:
    return f"⟨q:{_fmt(value)}|{unit.value}⟩"


def t(moment: datetime, tz: str) -> str:
    local = moment.astimezone(ZoneInfo(tz))
    return f"⟨t:{local.hour:02d}{local.minute:02d}⟩"


def d(moment: datetime | date, tz: str) -> str:
    day = moment.astimezone(ZoneInfo(tz)).date() if isinstance(moment, datetime) else moment
    return f"⟨d:{day.isoformat()}⟩"


def _fmt(value: float) -> str:
    return str(int(value)) if value == int(value) else str(value)


def speech(text: str, language: Language) -> str:
    """The line as the voice should say it: every mark in words."""
    return _collapse(_MARK.sub(lambda m: _spoken(m.group(1), m.group(2), language), text))


def display(text: str, language: Language) -> str:
    """The line as a screen should show it: digits, units as symbols."""
    return _collapse(_MARK.sub(lambda m: _shown(m.group(1), m.group(2), language), text))


def plain(text: str) -> str:
    """Display form in English conventions, for logs and prompts."""
    return display(text, Language.ENGLISH)


def _spoken(kind: str, raw: str, language: Language) -> str:
    match kind:
        case "n":
            return say_number(float(raw), language)
        case "q":
            value, unit = raw.split("|")
            return f"{say_number(float(value), language)} {_UNIT_SPOKEN[Unit(unit)][language]}"
        case "t":
            return _time_spoken(int(raw[:2]), int(raw[2:]), language)
        case _:
            return _date_text(date.fromisoformat(raw), language, spoken=True)


def _shown(kind: str, raw: str, language: Language) -> str:
    match kind:
        case "n":
            return raw
        case "q":
            value, unit = raw.split("|")
            return f"{value}{_UNIT_SHOWN[Unit(unit)]}"
        case "t":
            return f"{raw[:2]}:{raw[2:]}"
        case _:
            return _date_text(date.fromisoformat(raw), language, spoken=False)


def _time_spoken(hour: int, minute: int, language: Language) -> str:
    h12 = hour % 12 or 12
    match language:
        case Language.HINDI:
            if minute == 0:
                return f"{say_number(h12, language)} बजे"
            return f"{say_number(h12, language)} बजकर {say_number(minute, language)} मिनट"
        case Language.TAMIL:
            if minute == 0:
                return f"{say_number(h12, language)} மணி"
            return f"{say_number(h12, language)} மணி {say_number(minute, language)} நிமிடம்"
        case _:
            suffix = "a.m." if hour < 12 else "p.m."
            return f"{h12}:{minute:02d} {suffix}"


def _date_text(day: date, language: Language, spoken: bool) -> str:
    month = _MONTHS[language].split()[day.month - 1]
    number = (
        say_number(day.day, language) if spoken and language != Language.ENGLISH else str(day.day)
    )
    if language == Language.TAMIL:
        return f"{month} {number}"
    return f"{number} {month}"


def _collapse(text: str) -> str:
    return re.sub(r"\s{2,}", " ", text).strip()
