"""The safety glossary: terms a translation must carry over, with their approved renderings.

If a source phrase names one of these things and the translation does not contain an
approved rendering of it, the translation is not trusted: the listener hears the template
parts plus a pointer to the original recording, and the supervisor sees a flag. Numbers are
checked the same way. The lists are short on purpose; each entry needs a native speaker's
sign-off before a plant relies on it.
"""

from dataclasses import dataclass

from paali.domain.model import Language
from paali.language.numbers import heard_numbers

GLOSSARY: dict[str, dict[Language, tuple[str, ...]]] = {
    "bearing": {
        Language.HINDI: ("बेयरिंग", "bearing"),
        Language.TAMIL: ("பேரிங்", "bearing"),
        Language.ENGLISH: ("bearing",),
    },
    "guard": {
        Language.HINDI: ("गार्ड", "guard"),
        Language.TAMIL: ("கார்டு", "கார்ட்", "guard"),
        Language.ENGLISH: ("guard",),
    },
    "interlock": {
        Language.HINDI: ("इंटरलॉक", "interlock"),
        Language.TAMIL: ("இன்டர்லாக்", "இண்டர்லாக்", "interlock"),
        Language.ENGLISH: ("interlock",),
    },
    "leak": {
        Language.HINDI: ("लीक", "रिसाव", "रिस", "leak"),
        Language.TAMIL: ("கசிவு", "கசிகிறது", "லீக்", "leak"),
        Language.ENGLISH: ("leak",),
    },
    "grease": {
        Language.HINDI: ("ग्रीस", "grease"),
        Language.TAMIL: ("கிரீஸ்", "grease"),
        Language.ENGLISH: ("grease",),
    },
    "temporary": {
        Language.HINDI: ("टेम्परेरी", "अस्थायी", "temporary", "kaam chalau", "काम चलाऊ"),
        Language.TAMIL: ("தற்காலிக", "டெம்பரரி", "temporary"),
        Language.ENGLISH: ("temporary", "temporarily"),
    },
    "lockout": {
        Language.HINDI: ("लॉकआउट", "लॉक आउट", "lockout"),
        Language.TAMIL: ("லாக்அவுட்", "லாக் அவுட்", "lockout"),
        Language.ENGLISH: ("lockout", "locked out", "lock out"),
    },
    "steam": {
        Language.HINDI: ("भाप", "स्टीम", "steam"),
        Language.TAMIL: ("நீராவி", "ஸ்டீம்", "steam"),
        Language.ENGLISH: ("steam",),
    },
    "gasket": {
        Language.HINDI: ("गैस्केट", "gasket"),
        Language.TAMIL: ("கேஸ்கெட்", "காஸ்கெட்", "gasket"),
        Language.ENGLISH: ("gasket",),
    },
    "motor": {
        Language.HINDI: ("मोटर", "motor"),
        Language.TAMIL: ("மோட்டார்", "motor"),
        Language.ENGLISH: ("motor",),
    },
    "valve": {
        Language.HINDI: ("वाल्व", "valve"),
        Language.TAMIL: ("வால்வ்", "வால்வு", "valve"),
        Language.ENGLISH: ("valve",),
    },
    "belt": {
        Language.HINDI: ("बेल्ट", "belt"),
        Language.TAMIL: ("பெல்ட்", "belt"),
        Language.ENGLISH: ("belt",),
    },
    "filter": {
        Language.HINDI: ("फिल्टर", "फ़िल्टर", "filter"),
        Language.TAMIL: ("ஃபில்டர்", "பில்டர்", "filter"),
        Language.ENGLISH: ("filter",),
    },
    "wire": {
        Language.HINDI: ("तार", "वायर", "wire"),
        Language.TAMIL: ("வயர்", "கம்பி", "wire"),
        Language.ENGLISH: ("wire", "cable"),
    },
}


@dataclass(frozen=True)
class GlossaryCheck:
    ok: bool
    problems: tuple[str, ...]


def _contains(text: str, terms: tuple[str, ...]) -> bool:
    low = text.lower()
    return any(term.lower() in low for term in terms)


def check(
    source: str, source_lang: Language, english: str, target: str, target_lang: Language
) -> GlossaryCheck:
    """Does the translation keep every glossary term and every number of the source?"""
    problems: list[str] = []
    for concept, renderings in GLOSSARY.items():
        named = _contains(source, renderings[source_lang]) or _contains(
            english, renderings[Language.ENGLISH]
        )
        if named and not _contains(target, renderings[target_lang]):
            problems.append(f"'{concept}' is not in the translation")
    if sorted(heard_numbers(source)) != sorted(heard_numbers(target)):
        problems.append("a number changed in translation")
    return GlossaryCheck(not problems, tuple(problems))
