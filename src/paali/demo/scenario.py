"""The scripted shift change behind the simulator, the tests and the demo video.

Ramesh ends the night shift and hands over the stenter in Hindi; Selvi starts the morning
shift and hears it in Tamil; nobody acknowledges the soft-flow dyer's steam leak, so Paali
calls Karthik, the shift supervisor. The extraction table is what a correct model returns
for each line, used when running offline.
"""

from paali.domain.model import (
    Hazard,
    Language,
    Limit,
    LimitParameter,
    MachineState,
    NoteFields,
    Phrase,
    Unit,
)
from paali.understand.extract import Draft, Heard, Intent

RAMESH_REPORT = "बेयरिंग गरम हो रहा है, टेम्परेरी ग्रीस डाली है, साठ परसेंट से ऊपर मत चलाना।"
RAMESH_PENDING = "बेयरिंग बदलना है।"
RAMESH_CONFIRM = "हाँ।"
RAMESH_QUESTION = "मशीन 4 पे पिछली बार ये आवाज़ कब आई थी, क्या किया था?"
RAMESH_DONE = "बस।"

SELVI_TEACH_BACK = "அறுபது சதவீதம் வரை."
KARTHIK_TAKES = "Yes, I will."

EXTRACTIONS: dict[str, Heard] = {
    RAMESH_REPORT: Heard(
        Intent.REPORT,
        (
            Draft(
                "new",
                NoteFields(
                    problem=Phrase(src="बेयरिंग गरम हो रहा है", en="bearing overheating"),
                    action=Phrase(src="टेम्परेरी ग्रीस डाली", en="applied temporary grease"),
                    state=MachineState.RUNNING_RESTRICTED,
                    limit=Limit(parameter=LimitParameter.SPEED, value=60, unit=Unit.PERCENT),
                    hazards=(Hazard.OVERHEATING, Hazard.TEMPORARY_FIX),
                ),
            ),
        ),
    ),
    RAMESH_PENDING: Heard(
        Intent.REPORT,
        (Draft("new", NoteFields(pending=Phrase(src="बेयरिंग बदलना है", en="replace the bearing"))),),
    ),
    RAMESH_QUESTION: Heard(Intent.ASK_HISTORY, ()),
}

TRANSLATIONS: dict[tuple[str, Language], str] = {
    ("बेयरिंग गरम हो रहा है", Language.TAMIL): "பேரிங் சூடாகிறது",
    ("टेम्परेरी ग्रीस डाली", Language.TAMIL): "தற்காலிகமாக கிரீஸ் போடப்பட்டது",
    ("बेयरिंग बदलना है", Language.TAMIL): "பேரிங் மாற்ற வேண்டும்",
    ("दरवाज़े की गैस्केट से भाप लीक हो रही है", Language.TAMIL): "கதவு கேஸ்கெட்டில் இருந்து நீராவி கசிகிறது",
    ("कुछ नहीं, बस नज़र रखी", Language.TAMIL): "எதுவும் இல்லை, கவனித்துக்கொண்டோம்",
    ("गैस्केट बदलनी है", Language.TAMIL): "கேஸ்கெட் மாற்ற வேண்டும்",
    ("लिंट फिल्टर फिर से भर गया है", Language.TAMIL): "லிண்ட் ஃபில்டர் மீண்டும் அடைத்துவிட்டது",
    ("थोड़ा साफ़ किया", Language.TAMIL): "கொஞ்சம் சுத்தம் செய்தோம்",
    ("पूरा साफ़ करना है", Language.TAMIL): "முழுமையாக சுத்தம் செய்ய வேண்டும்",
}

# Which past issues a machine-memory question should find, offline.
RECALL_KEYWORDS: dict[str, tuple[str, ...]] = {RAMESH_QUESTION: ("noise",)}
