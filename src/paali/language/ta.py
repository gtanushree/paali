"""Tamil lines, in spoken Tamil as it is used on a floor (மெஷின், சொல்லுங்க, ஆமா), polite
but not literary. Written to avoid case suffixes on spoken numbers ("அதிகபட்சம் 60%" rather
than "60%-க்கு மேல்"), so the voice never has to inflect a number it reads out.
Needs a native speaker's review before a plant relies on it.
"""

from paali.domain.model import (
    Hazard,
    Language,
    Limit,
    LimitParameter,
    MachineState,
    NoteClass,
)
from paali.language.lines import Field, Lines, NoteView, PastIssue, first_name, said
from paali.language.marks import d, n, q, t

_PARAM = {
    LimitParameter.SPEED: "ஸ்பீடு",
    LimitParameter.TEMPERATURE: "டெம்பரேச்சர்",
    LimitParameter.PRESSURE: "பிரஷர்",
    LimitParameter.LOAD: "லோடு",
    LimitParameter.OTHER: "லிமிட்",
}
_STATE = {
    MachineState.RUNNING: "ஓடுது",
    MachineState.RUNNING_RESTRICTED: "லிமிட்ல ஓடுது",
    MachineState.STOPPED: "நிறுத்தியிருக்கு",
    MachineState.LOCKED_OUT: "லாக்அவுட் பண்ணியிருக்கு",
}
_HAZARD = {
    Hazard.GUARD_BYPASSED: "கார்டு எடுத்திருக்கு",
    Hazard.INTERLOCK_BYPASSED: "இன்டர்லாக் வேலை செய்யல",
    Hazard.LEAK: "லீக்",
    Hazard.OVERHEATING: "ரொம்ப சூடு",
    Hazard.ELECTRICAL: "கரண்ட் பிரச்சனை",
    Hazard.TEMPORARY_FIX: "தற்காலிக சரிசெய்தல்",
    Hazard.MAINTENANCE_IN_PROGRESS: "மெயின்டனன்ஸ் நடக்குது",
    Hazard.PERMIT_OPEN: "பெர்மிட் திறந்திருக்கு",
    Hazard.ABNORMAL_NOISE: "வித்தியாசமான சத்தம்",
    Hazard.VIBRATION: "வைப்ரேஷன்",
    Hazard.FIRE_RISK: "தீ அபாயம்",
    Hazard.OTHER: "வேற அபாயம்",
}
_LABEL = {
    "problem": "பிரச்சனை",
    "action": "செய்தது",
    "state": "இப்போ",
    "pending": "பாக்கி வேலை",
    "limit": "லிமிட்",
}


def _hello(who: str) -> str:
    return f"வணக்கம் {first_name(who)}!" if who else "வணக்கம்!"


class Tamil(Lines):
    language = Language.TAMIL

    def machine(self, number: int, name: str) -> str:
        return f"மெஷின் {n(number)}, {name}"

    def state(self, state: MachineState) -> str:
        return _STATE[state]

    def limit(self, limit: Limit) -> str:
        bound = "அதிகபட்சம்" if limit.bound == "max" else "குறைந்தபட்சம்"
        return f"{_PARAM[limit.parameter]} {bound} {q(limit.value, limit.unit)}"

    def limit_instruction(self, limit: Limit) -> str:
        if limit.bound == "max":
            return (
                f"{_PARAM[limit.parameter]} அதிகபட்சம் {q(limit.value, limit.unit)} "
                "வரைக்கும் மட்டும் ஓட்டுங்க"
            )
        return f"{_PARAM[limit.parameter]} குறைந்தபட்சம் {q(limit.value, limit.unit)} இருக்கணும்"

    def note_class(self, note_class: NoteClass) -> str:
        return {
            NoteClass.SAFETY_CRITICAL: "இது சேஃப்டி நோட்டா இருக்கும்",
            NoteClass.PENDING: "இது பாக்கி வேலையா இருக்கும்",
            NoteClass.INFO: "இது தகவலுக்கு",
        }[note_class]

    def hazard(self, hazard: Hazard) -> str:
        return _HAZARD[hazard]

    def none_said(self) -> str:
        return "ஒண்ணுமில்ல"

    def not_said(self) -> str:
        return "சொல்லல"

    def field_label(self, field: Field) -> str:
        return _LABEL[field]

    # --- handover ---------------------------------------------------------------

    def open_issues_intro(self, number: int, name: str, count: int, who: str) -> str:
        noun = (
            "இதுல ஒரு பிரச்சனை இன்னும் திறந்திருக்கு"
            if count == 1
            else f"இதுல {n(count)} பிரச்சனைகள் திறந்திருக்கு"
        )
        return f"{_hello(who)} {self.machine(number, name)}. {noun}."

    def issue_summary(self, view: NoteView) -> str:
        line = f"{d(view.at, view.tz)} முதல்: {self.phrase(view.problem)}"
        if view.limit:
            line += f", {self.limit(view.limit)}"
        return f"{line}."

    def ask_issue_update(self) -> str:
        return "இன்னும் அப்படியேதான் இருக்கா, ஏதாவது மாறியிருக்கா, இல்ல சரியாயிடுச்சா?"

    def carried_forward(self) -> str:
        return "சரி, அடுத்த ஷிஃப்டுக்கு மறுபடியும் சொல்லிடுறேன்."

    def resolved(self, needs_signoff: bool) -> str:
        if needs_signoff:
            return "அருமை, சரியாயிடுச்சு! எழுதிக்கிட்டேன். சூப்பர்வைசர் ஒரு தடவை கன்ஃபர்ம் பண்ணுவாங்க."
        return "சரி, எழுதிக்கிட்டேன்."

    def ask_report(self, number: int, name: str, first: bool, who: str = "") -> str:
        if first:
            return f"{_hello(who)} {self.machine(number, name)}. அடுத்த ஷிஃப்டுக்கு என்ன சொல்லணும்?"
        return "வேற ஏதாவது சொல்லணுமா?"

    def heard_problem(self, problem: str) -> str:
        return f"சரி, {problem}."

    def go_ahead(self) -> str:
        return "சொல்லுங்க."

    def ask_field(self, field: Field, limit_parameter: LimitParameter | None = None) -> str:
        match field:
            case "problem":
                return "என்ன பிரச்சனை?"
            case "action":
                return "இதுக்கு இதுவரைக்கும் என்ன பண்ணீங்க?"
            case "state":
                return "மெஷின் இப்போ ஓடுதா, நிறுத்தியிருக்கா?"
            case "pending":
                return "இனிமே என்ன வேலை பாக்கி இருக்கு?"
            case _:
                if limit_parameter in (None, LimitParameter.OTHER):
                    return "லிமிட் எவ்வளவு? நம்பர் சொல்லுங்க."
                return f"{_PARAM[limit_parameter]} எவ்வளவு வரைக்கும் வைக்கணும்? நம்பர் சொல்லுங்க."

    def readback(self, view: NoteView) -> str:
        parts = [f"சரி, நான் இப்படி எழுதியிருக்கேன்: {self.phrase(view.problem)}."]
        if said(view.action):
            parts.append(f"{view.action}.")
        elif view.action is not None:
            parts.append("இன்னும் ஒண்ணும் பண்ணல.")
        if view.state is not None and view.state in (MachineState.STOPPED, MachineState.LOCKED_OUT):
            parts.append(f"மெஷின் {_STATE[view.state]}.")
        if view.limit:
            parts.append(f"{self.limit(view.limit)}.")
        if said(view.pending):
            parts.append(f"பாக்கி: {view.pending}.")
        elif view.pending is not None:
            parts.append("பாக்கி ஒண்ணுமில்ல.")
        if view.note_class == NoteClass.SAFETY_CRITICAL:
            parts.append("இது சேஃப்டி நோட்டா இருக்கும்.")
        parts.append("சரியா?")
        return " ".join(parts)

    def ask_what_is_wrong(self) -> str:
        return "பரவாயில்ல. எதை மாத்தணும்? சரியானதைச் சொல்லுங்க."

    def saved(self) -> str:
        return "சூப்பர், சேவ் பண்ணிட்டேன்."

    def saved_for_review(self) -> str:
        return "கேட்டபடியே வச்சிருக்கேன். சூப்பர்வைசர் ஒரு தடவை பாப்பாங்க."

    def nothing_to_report(self) -> str:
        return "சரி, இந்த மெஷின்ல சொல்ல ஒண்ணுமில்லன்னு எழுதிக்கிட்டேன். நன்றி!"

    def handover_done(self) -> str:
        return "முடிஞ்சது! அடுத்த ஷிஃப்டுக்கு அவங்க மொழியில சொல்லிடுறேன். நன்றி!"

    def off_topic(self) -> str:
        return (
            "நான் இந்த மெஷினோட ஹேண்ட்ஓவர் மட்டும்தான் எழுதுவேன். "
            "மெஷின் பத்தி சொல்லுங்க, இல்லன்னா 'அவ்வளவுதான்'னு சொல்லுங்க."
        )

    def no_advice(self) -> str:
        return "ரிப்பேர் பத்தி நான் ஆலோசனை சொல்ல முடியாது, மெயின்டனன்ஸ் இல்லன்னா சூப்பர்வைசர்கிட்ட பேசுங்க."

    # --- briefing ---------------------------------------------------------------

    def brief_intro(self, number: int, name: str, safety: int, other: int, who: str = "") -> str:
        head = f"{_hello(who)} {self.machine(number, name)}."
        if safety == 0 and other == 0:
            return f"{head} இதுல திறந்த பிரச்சனை எதுவும் இல்ல."
        if safety == 0:
            return f"{head} இதுல {n(other)} நோட்ஸ் இருக்கு."
        noun = "ஒரு சேஃப்டி நோட் இருக்கு" if safety == 1 else f"{n(safety)} சேஃப்டி நோட்ஸ் இருக்கு"
        return f"{head} {noun}."

    def note_text(self, view: NoteView) -> str:
        parts = [f"{self.phrase(view.problem)}."]
        if said(view.action):
            parts.append(f"{view.action}.")
        if view.state is not None and view.state in (MachineState.STOPPED, MachineState.LOCKED_OUT):
            parts.append(f"மெஷின் {_STATE[view.state]}.")
        if view.limit:
            parts.append(f"{self.limit_instruction(view.limit)}.")
        if said(view.pending):
            parts.append(f"பாக்கி: {view.pending}.")
        parts.append(f"நேரம் {t(view.at, view.tz)}, {view.who} சொன்னாங்க.")
        return " ".join(parts)

    def ask_ack(self) -> str:
        return "புரிஞ்சுதா? ஆமான்னு சொல்லுங்க."

    def ask_teach_back(self, limit: Limit) -> str:
        return f"புரிஞ்சுதா? {_PARAM[limit.parameter]} எவ்வளவு வரைக்கும் வைக்கணும்?"

    def say_the_number(self, limit: Limit) -> str:
        return f"நம்பர் மட்டும் சொல்லுங்க, {_PARAM[limit.parameter]} எவ்வளவு வரைக்கும்?"

    def acknowledged(self) -> str:
        return "சரி, எழுதிக்கிட்டேன். ஆனா ஞாபகம் வச்சுக்கோங்க, இதனால மெஷின் சேஃப்னு அர்த்தம் இல்ல."

    def teach_back_wrong(self, limit: Limit) -> str:
        return (
            f"இல்ல, லிமிட் {_PARAM[limit.parameter]} அதிகபட்சம் {q(limit.value, limit.unit)}. "
            "இன்னொரு தடவை சொல்லுங்க, எவ்வளவு வரைக்கும்?"
        )

    def teach_back_failed(self) -> str:
        return "பரவாயில்ல, சூப்பர்வைசர் இதைப் பத்தி உங்ககிட்ட பேசுவாங்க."

    def other_notes(self, count: int) -> str:
        return "மத்த நோட்ஸ்:" if count > 1 else "இன்னொரு நோட்:"

    def translation_unchecked(self) -> str:
        return "இந்த நோட்டோட மொழிபெயர்ப்பு உறுதியா இல்ல. 'ஒரிஜினல்'னு சொன்னா அசல் பதிவைப் போடுறேன்."

    def playing_original(self) -> str:
        return "இதோ அசல் பதிவு."

    def brief_done(self) -> str:
        return "அவ்வளவுதான். கவனமா வேலை பாருங்க!"

    def briefing_giving_up(self) -> str:
        return "இப்போ சரியா கேக்கல. கொஞ்ச நேரம் கழிச்சு மறுபடியும் டேக் ஸ்கேன் பண்ணுங்க."

    # --- escalation call --------------------------------------------------------

    def call_intro(self, plant: str) -> str:
        return f"வணக்கம், நான் பாலி, {plant} இலிருந்து பேசுறேன். இது ஒரு ஆட்டோமேட்டட் சேஃப்டி கால்."

    def call_item(self, view: NoteView, shift_name: str) -> str:
        parts = [
            f"{self.machine(view.machine_number, view.machine_name)}ல ஒரு சேஃப்டி நோட் இருக்கு, "
            f"ஷிஃப்ட் {shift_name} இன்னும் அதைக் கேக்கல.",
            f"{self.phrase(view.problem)}.",
        ]
        if view.limit:
            parts.append(f"{self.limit(view.limit)}.")
        parts.append(f"நேரம் {t(view.at, view.tz)}, {view.who} சொன்னாங்க.")
        return " ".join(parts)

    def call_ask(self) -> str:
        return (
            "இதை நீங்க பாத்துக்குவீங்களா? ஆமா அல்லது இல்லைன்னு சொல்லுங்க. "
            "மறுபடியும் கேக்கணும்னா 'மறுபடியும்'னு சொல்லுங்க."
        )

    def call_taken(self) -> str:
        return (
            "நன்றி! உங்க பேர்ல எழுதிக்கிட்டேன், வேற யாருக்கும் கால் போகாது. "
            "தயவுசெஞ்சு மெஷினுக்குப் போய் ஆபரேட்டர்கிட்ட சொல்லிடுங்க."
        )

    def call_declined(self) -> str:
        return "சரி, அடுத்தவருக்கு கால் பண்றேன்."

    def call_unclear(self) -> str:
        return "மன்னிக்கணும், சரியா கேக்கல. இதை நீங்க பாத்துக்குவீங்களா? ஆமா அல்லது இல்லை?"

    def call_already_handled(self) -> str:
        return "நல்ல செய்தி, இந்த நோட்டை இதுக்குள்ள கேட்டுட்டாங்க. இப்போ ஒண்ணும் பண்ண வேண்டாம். நன்றி!"

    def call_goodbye_unclear(self) -> str:
        return "பரவாயில்ல, கொஞ்ச நேரத்துல மறுபடியும் கால் பண்றேன்."

    # --- machine memory ---------------------------------------------------------

    def memory_none(self) -> str:
        return "இந்த மெஷினோட பதிவுல இது மாதிரி முன்னாடி எதுவும் இல்ல."

    def memory_answer(self, past: list[PastIssue]) -> str:
        parts: list[str] = []
        for index, item in enumerate(past):
            lead = "போன தடவை" if index == 0 else "அதுக்கு முன்னாடி"
            parts.append(
                f"{lead}, {d(item.opened_at, item.tz)} அன்னைக்கு, {item.who} சொன்னது: {item.problem}."
            )
            if item.action:
                parts.append(f"அப்போ பண்ணது: {item.action}.")
            if item.closed_at and item.how_closed:
                parts.append(f"{d(item.closed_at, item.tz)} அன்னைக்கு சரியாச்சு: {item.how_closed}.")
            elif item.closed_at:
                parts.append(f"{d(item.closed_at, item.tz)} அன்னைக்கு மூடியாச்சு.")
            else:
                parts.append("இது இன்னும் திறந்திருக்கு.")
        return " ".join(parts)

    # --- turn mechanics ---------------------------------------------------------

    def not_heard(self) -> str:
        return "மன்னிக்கணும், கேக்கல. போனைப் பக்கத்துல வச்சுப் பேசுங்க."

    def say_yes_or_no(self) -> str:
        return "ஆமா அல்லது இல்லைன்னு மட்டும் சொல்லுங்க."

    def giving_up(self) -> str:
        return "இப்போ சரியா கேக்கல. கேட்டதை சூப்பர்வைசர் பாக்க வச்சிருக்கேன்."

    def busy_elsewhere(self) -> str:
        return "இந்த மெஷினோட ஹேண்ட்ஓவரை இப்போ வேற ஒருத்தர் பண்றாங்க. கொஞ்ச நேரம் கழிச்சு முயற்சி பண்ணுங்க."
