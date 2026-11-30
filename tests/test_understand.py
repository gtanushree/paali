import json
from types import SimpleNamespace

from paali.domain.model import (
    NONE_SAID,
    Hazard,
    Limit,
    LimitParameter,
    MachineState,
    NoteClass,
    NoteFields,
    Phrase,
    Unit,
)
from paali.understand.classify import classify
from paali.understand.extract import Draft, Intent, consolidate, parse_record
from paali.understand.guard import fill, guard, guard_none, guard_phrases, infer_state

LIMIT = Limit(parameter=LimitParameter.SPEED, value=60, unit=Unit.PERCENT)
HOT = Phrase(src="बेयरिंग गरम है", en="bearing hot")


def _tool_call(args: dict[str, object]) -> list[SimpleNamespace]:
    return [SimpleNamespace(function=SimpleNamespace(arguments=json.dumps(args)))]


def test_parse_record_reads_phrases_none_and_limits() -> None:
    heard = parse_record(
        _tool_call(
            {
                "intent": "report",
                "notes": [
                    {
                        "issue_ref": "new",
                        "problem": {"src": "बेयरिंग गरम है", "en": "bearing hot"},
                        "action": {"src": "none", "en": "none"},
                        "limit": {"parameter": "speed", "value": 60, "unit": "percent"},
                        "hazards": ["overheating", "overheating"],
                    }
                ],
            }
        ),
        "",
    )
    assert heard.intent == Intent.REPORT
    fields = heard.drafts[0].fields
    assert fields.action == NONE_SAID  # "none" spelled as a phrase is still "none"
    assert fields.limit == LIMIT
    assert fields.hazards == (Hazard.OVERHEATING,)


def test_parse_record_survives_garbage() -> None:
    assert parse_record(None, "x").drafts == ()
    bad = [SimpleNamespace(function=SimpleNamespace(arguments="{not json"))]
    assert parse_record(bad, "x").intent == Intent.OTHER


def test_one_problem_split_in_two_is_put_back_together() -> None:
    split = [
        Draft("new", NoteFields(problem=HOT, hazards=(Hazard.OVERHEATING,))),
        Draft("new", NoteFields(limit=LIMIT)),
    ]
    assert consolidate(split) == [
        Draft("new", NoteFields(problem=HOT, limit=LIMIT, hazards=(Hazard.OVERHEATING,)))
    ]
    # A model that files the limit itself as a "problem" is caught too.
    limit_as_problem = Draft(
        "new", NoteFields(problem=Phrase(src="साठ से ऊपर मत चलाना", en="not above 60"), limit=LIMIT)
    )
    assert len(consolidate([split[0], limit_as_problem])) == 1
    # Two real problems stay two notes.
    other = Draft("new", NoteFields(problem=Phrase(src="बेल्ट ढीली", en="belt loose")))
    assert len(consolidate([split[0], other])) == 2


def test_number_guard_drops_a_limit_nobody_said() -> None:
    fields = NoteFields(problem=HOT, limit=LIMIT)
    assert guard(fields, "साठ परसेंट से ऊपर मत चलाना") == (fields, False)
    guarded, dropped = guard(fields, "सत्तर परसेंट से ऊपर मत चलाना")
    assert dropped
    assert guarded.limit is None


def test_none_needs_a_spoken_negation() -> None:
    fields = NoteFields(problem=HOT, action=NONE_SAID, pending=NONE_SAID)
    assert guard_none(fields, "बेयरिंग गरम है").action is None
    assert guard_none(fields, "कुछ नहीं किया").action == NONE_SAID


def test_a_limit_means_running_with_a_limit_unless_stated() -> None:
    assert infer_state(NoteFields(limit=LIMIT)).state == MachineState.RUNNING_RESTRICTED
    stopped = NoteFields(limit=LIMIT, state=MachineState.STOPPED)
    assert infer_state(stopped).state == MachineState.STOPPED


def test_a_follow_up_answer_fills_but_never_overwrites() -> None:
    draft = NoteFields(problem=HOT)
    answer = NoteFields(
        problem=Phrase(src="बेयरिंग बदलना है", en="replace bearing"),
        pending=Phrase(src="बेयरिंग बदलना है", en="replace bearing"),
    )
    filled = fill(draft, answer)
    assert filled.problem == HOT
    assert filled.pending == answer.pending


def test_classification_only_raises() -> None:
    assert classify(NoteFields(problem=HOT), "lint saaf kiya")[0] == NoteClass.INFO
    assert (
        classify(NoteFields(problem=HOT, pending=Phrase(src="x", en="x")), "")[0]
        == NoteClass.PENDING
    )
    assert classify(NoteFields(problem=HOT, limit=LIMIT), "")[0] == NoteClass.SAFETY_CRITICAL
    # The model missed the hazard; the words in the transcript still make it safety-critical.
    note_class, reasons = classify(NoteFields(problem=HOT), "गार्ड हटा के चला रहे हैं")
    assert note_class == NoteClass.SAFETY_CRITICAL
    assert "गार्ड" in reasons[0]
    # Short safety words match whole words only: "तीர்ந்தது" is not "தீ" (fire).
    assert classify(NoteFields(problem=HOT), "வேலை தீர்ந்தது")[0] == NoteClass.INFO


def test_empty_phrases_are_not_said_and_limit_sentences_are_not_actions() -> None:
    heard = parse_record(
        _tool_call(
            {
                "intent": "report",
                "notes": [
                    {"issue_ref": "new", "problem": {"src": "बेयरिंग गरम", "en": "bearing hot"}},
                    {
                        "issue_ref": "new",
                        "problem": {"src": "", "en": ""},
                        "action": {"src": "60% से ऊपर मत चलाना", "en": "do not run above 60%"},
                        "limit": {"parameter": "speed", "value": 60, "unit": "percent"},
                    },
                ],
            }
        ),
        "",
    )
    assert len(heard.drafts) == 1
    fields = heard.drafts[0].fields
    assert fields.limit == LIMIT
    assert fields.action is None


def test_a_phrase_nobody_said_is_dropped() -> None:
    invented = NoteFields(
        problem=HOT, pending=Phrase(src="बेयरिंग badalna hai", en="replace bearing")
    )
    kept = guard_phrases(invented, "बेयरिंग गरम है, टेम्परेरी ग्रीस डाली है")
    assert kept.problem == HOT
    assert kept.pending is None
