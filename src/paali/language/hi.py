"""Hindi lines, in the floor's own Hindi: सेफ्टी, लिमिट, कन्फर्म, not textbook words.
Paali speaks in the first person feminine ("बता दूँगी").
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
    LimitParameter.SPEED: "स्पीड",
    LimitParameter.TEMPERATURE: "टेम्परेचर",
    LimitParameter.PRESSURE: "प्रेशर",
    LimitParameter.LOAD: "लोड",
    LimitParameter.OTHER: "लिमिट",
}
_STATE = {
    MachineState.RUNNING: "चल रही है",
    MachineState.RUNNING_RESTRICTED: "लिमिट पर चल रही है",
    MachineState.STOPPED: "बंद है",
    MachineState.LOCKED_OUT: "लॉकआउट है",
}
_HAZARD = {
    Hazard.GUARD_BYPASSED: "गार्ड हटा है",
    Hazard.INTERLOCK_BYPASSED: "इंटरलॉक काम नहीं कर रहा",
    Hazard.LEAK: "लीक",
    Hazard.OVERHEATING: "ज़्यादा गरम",
    Hazard.ELECTRICAL: "बिजली की दिक्कत",
    Hazard.TEMPORARY_FIX: "टेम्परेरी जुगाड़",
    Hazard.MAINTENANCE_IN_PROGRESS: "मेंटेनेंस चल रहा है",
    Hazard.PERMIT_OPEN: "परमिट खुला है",
    Hazard.ABNORMAL_NOISE: "अजीब आवाज़",
    Hazard.VIBRATION: "वाइब्रेशन",
    Hazard.FIRE_RISK: "आग का खतरा",
    Hazard.OTHER: "और कोई खतरा",
}
_LABEL = {
    "problem": "दिक्कत",
    "action": "क्या किया",
    "state": "अभी",
    "pending": "बाकी काम",
    "limit": "लिमिट",
}


def _hello(who: str) -> str:
    return f"नमस्ते {first_name(who)} जी!" if who else "नमस्ते!"


class Hindi(Lines):
    language = Language.HINDI

    def machine(self, number: int, name: str) -> str:
        return f"मशीन {n(number)}, {name}"

    def state(self, state: MachineState) -> str:
        return _STATE[state]

    def limit(self, limit: Limit) -> str:
        side = "से ऊपर नहीं" if limit.bound == "max" else "से नीचे नहीं"
        return f"{_PARAM[limit.parameter]} {q(limit.value, limit.unit)} {side}"

    def limit_instruction(self, limit: Limit) -> str:
        side = "से ऊपर" if limit.bound == "max" else "से नीचे"
        return f"{_PARAM[limit.parameter]} {q(limit.value, limit.unit)} {side} मत चलाइए"

    def note_class(self, note_class: NoteClass) -> str:
        return {
            NoteClass.SAFETY_CRITICAL: "ये सेफ्टी नोट रहेगा",
            NoteClass.PENDING: "ये बाकी काम में रहेगा",
            NoteClass.INFO: "ये जानकारी के लिए है",
        }[note_class]

    def hazard(self, hazard: Hazard) -> str:
        return _HAZARD[hazard]

    def none_said(self) -> str:
        return "कुछ नहीं"

    def not_said(self) -> str:
        return "नहीं बताया"

    def field_label(self, field: Field) -> str:
        return _LABEL[field]

    # --- handover ---------------------------------------------------------------

    def open_issues_intro(self, number: int, name: str, count: int, who: str) -> str:
        noun = "इस पर एक मुद्दा खुला है" if count == 1 else f"इस पर {n(count)} मुद्दे खुले हैं"
        return f"{_hello(who)} {self.machine(number, name)}। {noun}।"

    def issue_summary(self, view: NoteView) -> str:
        line = f"{d(view.at, view.tz)} से: {self.phrase(view.problem)}"
        if view.limit:
            line += f", {self.limit(view.limit)}"
        return f"{line}।"

    def ask_issue_update(self) -> str:
        return "अभी भी ऐसा ही है, कुछ बदला है, या ठीक हो गया?"

    def carried_forward(self) -> str:
        return "ठीक है, अगली शिफ्ट को फिर से बता दूँगी।"

    def resolved(self, needs_signoff: bool) -> str:
        if needs_signoff:
            return "अरे वाह, ठीक हो गया! लिख लिया। सुपरवाइज़र एक बार कन्फर्म कर लेंगे।"
        return "बढ़िया, लिख लिया।"

    def ask_report(self, number: int, name: str, first: bool, who: str = "") -> str:
        if first:
            return f"{_hello(who)} {self.machine(number, name)}। अगली शिफ्ट के लिए क्या बताना है?"
        return "और कुछ बताना है?"

    def heard_problem(self, problem: str) -> str:
        return f"अच्छा, {problem}।"

    def go_ahead(self) -> str:
        return "जी, बताइए।"

    def ask_field(self, field: Field, limit_parameter: LimitParameter | None = None) -> str:
        match field:
            case "problem":
                return "क्या दिक्कत है?"
            case "action":
                return "इसके लिए अभी तक क्या किया?"
            case "state":
                return "मशीन अभी चल रही है, या बंद है?"
            case "pending":
                return "और आगे क्या काम बाकी है?"
            case _:
                if limit_parameter in (None, LimitParameter.OTHER):
                    return "लिमिट कितनी है? नंबर बता दीजिए।"
                return f"{_PARAM[limit_parameter]} कितने तक रखनी है? नंबर बता दीजिए।"

    def readback(self, view: NoteView) -> str:
        parts = [f"तो मैंने ये लिखा: {self.phrase(view.problem)}।"]
        if said(view.action):
            parts.append(f"{view.action}।")
        elif view.action is not None:
            parts.append("अभी कुछ किया नहीं।")
        if view.state is not None and view.state in (MachineState.STOPPED, MachineState.LOCKED_OUT):
            parts.append(f"मशीन {_STATE[view.state]}।")
        if view.limit:
            parts.append(f"{self.limit(view.limit)} चलानी।")
        if said(view.pending):
            parts.append(f"बाकी: {view.pending}।")
        elif view.pending is not None:
            parts.append("बाकी कुछ नहीं।")
        if view.note_class == NoteClass.SAFETY_CRITICAL:
            parts.append("ये सेफ्टी नोट रहेगा।")
        parts.append("ठीक है?")
        return " ".join(parts)

    def ask_what_is_wrong(self) -> str:
        return "कोई बात नहीं। क्या बदलूँ? सही बात बोलिए।"

    def saved(self) -> str:
        return "बढ़िया, सेव कर लिया।"

    def saved_for_review(self) -> str:
        return "जैसा सुना, वैसा रख लिया। सुपरवाइज़र एक बार देख लेंगे।"

    def nothing_to_report(self) -> str:
        return "ठीक है, लिख लिया कि इस मशीन पर बताने को कुछ नहीं है। धन्यवाद!"

    def handover_done(self) -> str:
        return "हो गया! अगली शिफ्ट को उनकी भाषा में बता दूँगी। धन्यवाद!"

    def off_topic(self) -> str:
        return "मैं बस इस मशीन का हैंडओवर लिखती हूँ। मशीन के बारे में बताइए, या 'बस' बोल दीजिए।"

    def no_advice(self) -> str:
        return "मरम्मत की सलाह मैं नहीं दे सकती, मेंटेनेंस या सुपरवाइज़र से बात कीजिए।"

    # --- briefing ---------------------------------------------------------------

    def brief_intro(self, number: int, name: str, safety: int, other: int, who: str = "") -> str:
        head = f"{_hello(who)} {self.machine(number, name)}।"
        if safety == 0 and other == 0:
            return f"{head} इस पर कोई खुला मुद्दा नहीं है।"
        if safety == 0:
            return f"{head} इस पर {n(other)} नोट हैं।"
        noun = "एक सेफ्टी नोट है" if safety == 1 else f"{n(safety)} सेफ्टी नोट हैं"
        return f"{head} {noun}।"

    def note_text(self, view: NoteView) -> str:
        parts = [f"{self.phrase(view.problem)}।"]
        if said(view.action):
            parts.append(f"{view.action}।")
        if view.state is not None and view.state in (MachineState.STOPPED, MachineState.LOCKED_OUT):
            parts.append(f"मशीन {_STATE[view.state]}।")
        if view.limit:
            parts.append(f"{self.limit_instruction(view.limit)}।")
        if said(view.pending):
            parts.append(f"बाकी: {view.pending}।")
        parts.append(f"{view.who} ने {t(view.at, view.tz)} पर बताया।")
        return " ".join(parts)

    def ask_ack(self) -> str:
        return "समझ गए? हाँ बोल दीजिए।"

    def ask_teach_back(self, limit: Limit) -> str:
        return f"समझ गए? तो {_PARAM[limit.parameter]} कितने तक रखनी है?"

    def say_the_number(self, limit: Limit) -> str:
        return f"बस नंबर बोल दीजिए, {_PARAM[limit.parameter]} कितने तक?"

    def acknowledged(self) -> str:
        return "ठीक है, लिख लिया। बस ध्यान रहे, इससे मशीन सेफ नहीं मानी जाती।"

    def teach_back_wrong(self, limit: Limit) -> str:
        return (
            f"नहीं, लिमिट है {_PARAM[limit.parameter]} {q(limit.value, limit.unit)} तक। "
            "एक बार फिर बोलिए, कितने तक?"
        )

    def teach_back_failed(self) -> str:
        return "कोई बात नहीं, सुपरवाइज़र आपसे इस बारे में बात करेंगे।"

    def other_notes(self, count: int) -> str:
        return "बाकी नोट:" if count > 1 else "एक और नोट:"

    def translation_unchecked(self) -> str:
        return "इस नोट का अनुवाद पक्का नहीं है, 'ओरिजिनल' बोलेंगे तो असली रिकॉर्डिंग सुना दूँगी।"

    def playing_original(self) -> str:
        return "ये रही असली रिकॉर्डिंग।"

    def brief_done(self) -> str:
        return "बस इतना ही। ध्यान से काम कीजिए!"

    def briefing_giving_up(self) -> str:
        return "अभी ठीक से सुनाई नहीं दे रहा। थोड़ी देर में फिर से टैग स्कैन कीजिए।"

    # --- escalation call --------------------------------------------------------

    def call_intro(self, plant: str) -> str:
        return f"नमस्ते, मैं पाली बोल रही हूँ, {plant} से। ये एक ऑटोमेटेड सेफ्टी कॉल है।"

    def call_item(self, view: NoteView, shift_name: str) -> str:
        parts = [
            f"{self.machine(view.machine_number, view.machine_name)} पर एक सेफ्टी नोट है, "
            f"जो शिफ्ट {shift_name} ने अभी तक नहीं सुना।",
            f"{self.phrase(view.problem)}।",
        ]
        if view.limit:
            parts.append(f"{self.limit(view.limit)}।")
        parts.append(f"{view.who} ने {t(view.at, view.tz)} पर बताया।")
        return " ".join(parts)

    def call_ask(self) -> str:
        return "क्या आप इसे देख लेंगे? हाँ या ना बोलिए। दोबारा सुनना हो तो 'दोबारा' बोलिए।"

    def call_taken(self) -> str:
        return (
            "धन्यवाद! आपके नाम पर लिख लिया, अब किसी और को कॉल नहीं जाएगी। "
            "प्लीज़ मशीन पर जाकर ऑपरेटर को बता दीजिए।"
        )

    def call_declined(self) -> str:
        return "ठीक है, मैं अगले व्यक्ति को कॉल करती हूँ।"

    def call_unclear(self) -> str:
        return "माफ़ कीजिए, ठीक से सुनाई नहीं दिया। क्या आप इसे देख लेंगे? हाँ या ना?"

    def call_already_handled(self) -> str:
        return "अच्छी ख़बर, ये नोट इस बीच सुन लिया गया है। अब कुछ करने की ज़रूरत नहीं। धन्यवाद!"

    def call_goodbye_unclear(self) -> str:
        return "कोई बात नहीं, मैं थोड़ी देर में फिर कॉल करूँगी।"

    # --- machine memory ---------------------------------------------------------

    def memory_none(self) -> str:
        return "इस मशीन के रिकॉर्ड में ऐसा कुछ पहले नहीं मिला।"

    def memory_answer(self, past: list[PastIssue]) -> str:
        parts: list[str] = []
        for index, item in enumerate(past):
            lead = "पिछली बार" if index == 0 else "उससे पहले"
            parts.append(
                f"{lead}, {d(item.opened_at, item.tz)} को, {item.who} ने बताया था: {item.problem}।"
            )
            if item.action:
                parts.append(f"तब किया था: {item.action}।")
            if item.closed_at and item.how_closed:
                parts.append(f"{d(item.closed_at, item.tz)} को ठीक हुआ: {item.how_closed}।")
            elif item.closed_at:
                parts.append(f"{d(item.closed_at, item.tz)} को बंद हुआ।")
            else:
                parts.append("ये अभी भी खुला है।")
        return " ".join(parts)

    # --- turn mechanics ---------------------------------------------------------

    def not_heard(self) -> str:
        return "माफ़ कीजिए, सुनाई नहीं दिया। फ़ोन पास रखकर बोलिए।"

    def say_yes_or_no(self) -> str:
        return "बस हाँ या ना बोल दीजिए।"

    def giving_up(self) -> str:
        return "अभी ठीक से सुनाई नहीं दे रहा। जो सुना, वो सुपरवाइज़र के देखने के लिए रख लिया है।"

    def busy_elsewhere(self) -> str:
        return "इस मशीन का हैंडओवर अभी कोई और दे रहा है। थोड़ी देर बाद कोशिश कीजिए।"
