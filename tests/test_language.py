from datetime import UTC, datetime

import pytest

from paali.domain.model import (
    Hazard,
    Language,
    Limit,
    LimitParameter,
    MachineState,
    NoteClass,
    Unit,
)
from paali.language import lines_for
from paali.language.glossary import check
from paali.language.lines import NoteView, PastIssue
from paali.language.marks import display, q, speech, t
from paali.language.numbers import heard_numbers, say_number
from paali.language.replies import (
    IssueUpdate,
    Reply,
    asks_history,
    issue_update,
    nothing_more,
    yes_no,
)

ALL = list(Language)


@pytest.mark.parametrize("language", ALL)
@pytest.mark.parametrize("value", [0, 1, 7, 12, 19, 20, 21, 45, 60, 65, 99, 100, 105, 250, 999])
def test_every_spoken_number_is_heard_back(language: Language, value: int) -> None:
    assert heard_numbers(say_number(value, language)) == [value]


def test_numbers_in_transcripts() -> None:
    assert heard_numbers("साठ परसेंट से ऊपर मत चलाना") == [60]
    assert heard_numbers("அறுபது சதவீதம் வரை") == [60]
    assert heard_numbers("pressure 2.5 bar, speed sixty-five") == [2.5, 65]
    assert heard_numbers("saath percent") == [60]
    assert heard_numbers("do it now") == []  # "do" is not read as two


def test_marks_render_words_for_speech_and_digits_for_screens() -> None:
    line = f"स्पीड {q(60, Unit.PERCENT)} से ऊपर नहीं"
    assert speech(line, Language.HINDI) == "स्पीड साठ प्रतिशत से ऊपर नहीं"
    assert display(line, Language.HINDI) == "स्पीड 60% से ऊपर नहीं"
    at = datetime(2026, 12, 1, 0, 22, tzinfo=UTC)  # 05:52 in Kolkata
    assert display(t(at, "Asia/Kolkata"), Language.TAMIL) == "05:52"
    assert speech(t(at, "Asia/Kolkata"), Language.HINDI) == "पाँच बजकर बावन मिनट"


VIEW = NoteView(
    machine_number=4,
    machine_name="Stenter",
    problem="bearing overheating",
    action="none",
    state=MachineState.RUNNING_RESTRICTED,
    pending=None,
    limit=Limit(parameter=LimitParameter.SPEED, value=60, unit=Unit.PERCENT),
    hazards=(Hazard.OVERHEATING,),
    note_class=NoteClass.SAFETY_CRITICAL,
    who="Ramesh",
    at=datetime(2026, 12, 1, 0, 22, tzinfo=UTC),
    tz="Asia/Kolkata",
)


@pytest.mark.parametrize("language", ALL)
def test_every_line_renders_in_every_language(language: Language) -> None:
    lines = lines_for(language)
    rendered: list[str] = [
        lines.readback(VIEW),
        lines.note_text(VIEW),
        lines.issue_summary(VIEW),
        lines.call_item(VIEW, "A"),
        lines.brief_intro(4, "Stenter", 1, 2),
        lines.open_issues_intro(4, "Stenter", 2, "Ramesh Kumar"),
        lines.heard_problem("bearing hot"),
        lines.say_the_number(VIEW.limit),  # type: ignore[arg-type]
        lines.off_topic(),
        lines.no_advice(),
        lines.memory_answer(
            [
                PastIssue(
                    VIEW.at,
                    "Murugan",
                    "noise",
                    "grease",
                    VIEW.at,
                    "bearing replaced",
                    "Asia/Kolkata",
                )
            ]
        ),
        lines.ask_teach_back(VIEW.limit),  # type: ignore[arg-type]
        lines.teach_back_wrong(VIEW.limit),  # type: ignore[arg-type]
    ]
    rendered += [lines.hazard(h) for h in Hazard]
    rendered += [lines.state(s) for s in MachineState]
    rendered += [lines.note_class(c) for c in NoteClass]
    rendered += [
        lines.ask_field(f, LimitParameter.SPEED)
        for f in ("problem", "action", "state", "pending", "limit")
    ]
    for line in rendered:
        assert line.strip()
        for form in (speech(line, language), display(line, language)):
            assert "⟨" not in form
            assert "⟩" not in form
    assert "60" in display(lines.readback(VIEW), language)


def test_keyword_fast_path_is_conservative() -> None:
    assert yes_no("हाँ") == Reply.YES
    assert yes_no("சரி") == Reply.YES
    assert yes_no("nahi, galat") == Reply.NO
    assert yes_no("haan nahi") is None  # contradictory: ask a model or ask again
    assert yes_no("haan lekin speed sattar percent hai") is None  # long: carries a correction
    assert nothing_more("बस")
    assert nothing_more("அவ்வளவுதான்")
    assert issue_update("वैसा ही है") == IssueUpdate.SAME
    assert issue_update("बेयरिंग बदल दिया") == IssueUpdate.FIXED
    assert asks_history("पिछली बार कब हुआ था?")


def test_glossary_flags_a_lost_term_or_a_changed_number() -> None:
    ok = check(
        "बेयरिंग बदलना है", Language.HINDI, "replace bearing", "பேரிங் மாற்ற வேண்டும்", Language.TAMIL
    )
    assert ok.ok
    lost = check("गार्ड हटाया है", Language.HINDI, "guard removed", "மூடி அகற்றப்பட்டது", Language.TAMIL)
    assert not lost.ok
    assert "guard" in lost.problems[0]
    number = check(
        "दो बार से ऊपर नहीं", Language.HINDI, "not above 2 bar", "மூன்று பார் வரை", Language.TAMIL
    )
    assert not number.ok
