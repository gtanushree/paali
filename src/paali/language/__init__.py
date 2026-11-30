"""Paali's languages: what it can say, and how it hears numbers and short replies."""

from paali.domain.model import Language
from paali.language.en import English
from paali.language.hi import Hindi
from paali.language.lines import Lines
from paali.language.ta import Tamil

_LINES: dict[Language, Lines] = {
    Language.HINDI: Hindi(),
    Language.TAMIL: Tamil(),
    Language.ENGLISH: English(),
}


def lines_for(language: Language) -> Lines:
    return _LINES[language]
