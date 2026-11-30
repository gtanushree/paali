"""Numbers, said and heard, in each language.

Paali never lets a model write a number it speaks. Templates mark numbers (see marks.py) and
this module turns them into words for the voice. The same tables read numbers back out of a
transcript, for the number guard and for teach-back acknowledgements.
"""

import re

from paali.domain.model import Language

_HI = [
    "शून्य",
    "एक",
    "दो",
    "तीन",
    "चार",
    "पाँच",
    "छह",
    "सात",
    "आठ",
    "नौ",
    "दस",
    "ग्यारह",
    "बारह",
    "तेरह",
    "चौदह",
    "पंद्रह",
    "सोलह",
    "सत्रह",
    "अठारह",
    "उन्नीस",
    "बीस",
    "इक्कीस",
    "बाईस",
    "तेईस",
    "चौबीस",
    "पच्चीस",
    "छब्बीस",
    "सत्ताईस",
    "अट्ठाईस",
    "उनतीस",
    "तीस",
    "इकतीस",
    "बत्तीस",
    "तैंतीस",
    "चौंतीस",
    "पैंतीस",
    "छत्तीस",
    "सैंतीस",
    "अड़तीस",
    "उनतालीस",
    "चालीस",
    "इकतालीस",
    "बयालीस",
    "तैंतालीस",
    "चवालीस",
    "पैंतालीस",
    "छियालीस",
    "सैंतालीस",
    "अड़तालीस",
    "उनचास",
    "पचास",
    "इक्यावन",
    "बावन",
    "तिरेपन",
    "चौवन",
    "पचपन",
    "छप्पन",
    "सत्तावन",
    "अट्ठावन",
    "उनसठ",
    "साठ",
    "इकसठ",
    "बासठ",
    "तिरेसठ",
    "चौंसठ",
    "पैंसठ",
    "छियासठ",
    "सड़सठ",
    "अड़सठ",
    "उनहत्तर",
    "सत्तर",
    "इकहत्तर",
    "बहत्तर",
    "तिहत्तर",
    "चौहत्तर",
    "पचहत्तर",
    "छिहत्तर",
    "सतहत्तर",
    "अठहत्तर",
    "उन्यासी",
    "अस्सी",
    "इक्यासी",
    "बयासी",
    "तिरासी",
    "चौरासी",
    "पचासी",
    "छियासी",
    "सत्तासी",
    "अट्ठासी",
    "नवासी",
    "नब्बे",
    "इक्यानवे",
    "बानवे",
    "तिरानवे",
    "चौरानवे",
    "पंचानवे",
    "छियानवे",
    "सत्तानवे",
    "अट्ठानवे",
    "निन्यानवे",
]

# Romanised Hindi as speech recognition sometimes writes it in code-mixed mode. Words that
# are also common English or Hindi words ("do", "sat", "tin", "che") are left out: a false
# number could otherwise satisfy the number guard or a teach-back.
_HI_ROMAN = {
    "ek": 1,
    "teen": 3,
    "char": 4,
    "chaar": 4,
    "paanch": 5,
    "panch": 5,
    "chhe": 6,
    "saat": 7,
    "aath": 8,
    "nau": 9,
    "das": 10,
    "bees": 20,
    "tees": 30,
    "chalis": 40,
    "chaalis": 40,
    "pachas": 50,
    "pachaas": 50,
    "saath": 60,
    "sath": 60,
    "sattar": 70,
    "assi": 80,
    "nabbe": 90,
    "sau": 100,
    "pachattar": 75,
    "pachhattar": 75,
    "pachpan": 55,
    "paintalis": 45,
    "pacchis": 25,
    "pachees": 25,
}

_TA_UNITS = [
    "பூஜ்ஜியம்",
    "ஒன்று",
    "இரண்டு",
    "மூன்று",
    "நான்கு",
    "ஐந்து",
    "ஆறு",
    "ஏழு",
    "எட்டு",
    "ஒன்பது",
    "பத்து",
    "பதினொன்று",
    "பன்னிரண்டு",
    "பதிமூன்று",
    "பதினான்கு",
    "பதினைந்து",
    "பதினாறு",
    "பதினேழு",
    "பதினெட்டு",
    "பத்தொன்பது",
]
_TA_TENS = {
    2: ("இருபது", "இருபத்து"),
    3: ("முப்பது", "முப்பத்து"),
    4: ("நாற்பது", "நாற்பத்து"),
    5: ("ஐம்பது", "ஐம்பத்து"),
    6: ("அறுபது", "அறுபத்து"),
    7: ("எழுபது", "எழுபத்து"),
    8: ("எண்பது", "எண்பத்து"),
    9: ("தொண்ணூறு", "தொண்ணூற்று"),
}
_TA_HUNDREDS = {
    1: ("நூறு", "நூற்று"),
    2: ("இருநூறு", "இருநூற்று"),
    3: ("முந்நூறு", "முந்நூற்று"),
    4: ("நானூறு", "நானூற்று"),
    5: ("ஐநூறு", "ஐநூற்று"),
    6: ("அறுநூறு", "அறுநூற்று"),
    7: ("எழுநூறு", "எழுநூற்று"),
    8: ("எண்ணூறு", "எண்ணூற்று"),
    9: ("தொள்ளாயிரம்", "தொள்ளாயிரத்து"),
}

_EN_UNITS = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_EN_TENS = ["_", "_", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _hi(n: int) -> str:
    if n < 100:
        return _HI[n]
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        head = "सौ" if hundreds == 1 else f"{_HI[hundreds]} सौ"
        return head if rest == 0 else f"{head} {_HI[rest]}"
    thousands, rest = divmod(n, 1000)
    head = f"{_hi(thousands)} हज़ार"
    return head if rest == 0 else f"{head} {_hi(rest)}"


def _ta(n: int) -> str:
    if n < 20:
        return _TA_UNITS[n]
    if n < 100:
        tens, unit = divmod(n, 10)
        whole, joining = _TA_TENS[tens]
        return whole if unit == 0 else f"{joining} {_TA_UNITS[unit]}"
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        whole, joining = _TA_HUNDREDS[hundreds]
        return whole if rest == 0 else f"{joining} {_ta(rest)}"
    return str(n)  # beyond what a shop-floor limit needs; digits are read as digits


def _en(n: int) -> str:
    if n < 20:
        return _EN_UNITS[n]
    if n < 100:
        tens, unit = divmod(n, 10)
        return _EN_TENS[tens] if unit == 0 else f"{_EN_TENS[tens]}-{_EN_UNITS[unit]}"
    if n < 1000:
        hundreds, rest = divmod(n, 100)
        head = f"{_EN_UNITS[hundreds]} hundred"
        return head if rest == 0 else f"{head} {_en(rest)}"
    thousands, rest = divmod(n, 1000)
    head = f"{_en(thousands)} thousand"
    return head if rest == 0 else f"{head} {_en(rest)}"


_POINT = {Language.HINDI: "दशमलव", Language.TAMIL: "புள்ளி", Language.ENGLISH: "point"}


def say_number(value: float, language: Language) -> str:
    """A number as words in the language. Decimals are read digit by digit after the point."""
    if value < 0:
        raise ValueError("negative quantities are not spoken")
    whole = int(value)
    words = {Language.HINDI: _hi, Language.TAMIL: _ta, Language.ENGLISH: _en}[language]
    if value == whole:
        return words(whole)
    decimals = f"{value:.2f}".split(".")[1].rstrip("0")
    digits = " ".join(words(int(d)) for d in decimals)
    return f"{words(whole)} {_POINT[language]} {digits}"


def _vocabulary() -> dict[str, int]:
    vocab: dict[str, int] = {}
    vocab.update({word: i for i, word in enumerate(_HI)})
    vocab["सौ"] = 100
    vocab.update(_HI_ROMAN)
    vocab.update({word: i for i, word in enumerate(_TA_UNITS)})
    for tens, (whole, joining) in _TA_TENS.items():
        vocab[whole] = tens * 10
        vocab[joining] = tens * 10
        vocab[joining.replace("த்து", "த்தி")] = tens * 10  # இருபத்தி, common in speech
    for hundreds, (whole, joining) in _TA_HUNDREDS.items():
        vocab[whole] = hundreds * 100
        vocab[joining] = hundreds * 100
    vocab.update({word: i for i, word in enumerate(_EN_UNITS)})
    vocab.update({word: (i * 10) for i, word in enumerate(_EN_TENS) if word != "_"})
    vocab["hundred"] = 100
    return vocab


_WORDS = _vocabulary()
_JOINING = {w for _, j in _TA_TENS.values() for w in (j, j.replace("த்து", "த்தி"))} | {
    j for _, j in _TA_HUNDREDS.values()
}
_TOKEN = re.compile(r"\d+(?:\.\d+)?|[^\s\d.,;:!?%।()\"'“”-]+")


def heard_numbers(text: str) -> list[float]:
    """Every number in a transcript, written as digits or spoken in Hindi, Tamil or English.

    Adjacent number words combine the way they are spoken: "two hundred fifty" is 250,
    "அறுபத்து ஐந்து" is 65.
    """
    numbers: list[float] = []
    current: float | None = None
    joining_open = False
    for token in _TOKEN.findall(text.lower()):
        if token[0].isdigit():
            if current is not None:
                numbers.append(current)
            numbers.append(float(token))
            current, joining_open = None, False
            continue
        value = _WORDS.get(token)
        if value is None:
            if current is not None:
                numbers.append(current)
            current, joining_open = None, False
            continue
        if current is None:
            current = float(value)
        elif value == 100 and current < 10:
            current *= 100  # "two hundred"
        elif joining_open or (current % 10 == 0 and value < 10) or current % 100 == 0:
            current += value
        else:
            numbers.append(current)
            current = float(value)
        joining_open = token in _JOINING
    if current is not None:
        numbers.append(current)
    return numbers
