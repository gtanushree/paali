"""Each conversation driven end to end, with offline stand-ins for every model."""

from dataclasses import replace

from paali.conversation.briefing import BriefingCall
from paali.conversation.escalation_call import EscalationCall
from paali.conversation.handover import HandoverCall, Stage
from paali.demo import scenario
from paali.demo.fakes import ScriptedExtractor
from paali.demo.seed import DemoIds
from paali.demo.shift import Clock
from paali.domain.model import Limit, LimitParameter, NoteClass, NoteFields, Phrase, Unit
from paali.escalation.dialer import BrowserDialer
from paali.escalation.scheduler import tick
from paali.language.marks import plain
from paali.log.plantlog import PlantLog
from paali.services import Services
from paali.understand.extract import Draft, Heard, Intent


def _handover(
    log: PlantLog, ids: DemoIds, services: Services, machine: int = 4, person: str = "ramesh"
) -> HandoverCall:
    return HandoverCall(
        log,
        services.extractor,
        services.decider,
        services.renderer,
        services.recaller,
        machine_id=ids.machines[machine],
        person_id=ids.people[person],
        channel="simulator",
    )


async def test_handover_asks_only_for_what_is_missing_then_reads_back(
    log: PlantLog, ids: DemoIds, services: Services
) -> None:
    call = _handover(log, ids, services)
    opening = await call.opening()
    assert "अगली शिफ्ट" in opening.text
    asked = await call.hear(scenario.RAMESH_REPORT)
    # It says back the gist, then asks only for what was not said.
    assert plain(asked.text) == "अच्छा, बेयरिंग गरम हो रहा है। और आगे क्या काम बाकी है?"
    readback = await call.hear(scenario.RAMESH_PENDING)
    shown = plain(readback.text)
    assert "60%" in shown
    assert "बेयरिंग बदलना है" in shown
    assert "सेफ्टी" in shown
    assert call.stage == Stage.CONFIRM
    saved = await call.hear(scenario.RAMESH_CONFIRM)
    assert "सेव कर लिया" in saved.text
    note = log.state.notes[call.saved[0]]
    assert note.confirmed
    assert note.note_class == NoteClass.SAFETY_CRITICAL
    assert note.fields.limit is not None
    assert note.fields.limit.value == 60
    done = await call.hear(scenario.RAMESH_DONE)
    assert done.end


async def test_nothing_is_saved_without_a_yes(
    log: PlantLog, ids: DemoIds, services: Services
) -> None:
    seventy = Limit(parameter=LimitParameter.SPEED, value=70, unit=Unit.PERCENT)
    correction = Heard(Intent.REPORT, (Draft("new", NoteFields(limit=seventy)),))
    extractor = ScriptedExtractor({**scenario.EXTRACTIONS, "नहीं, सत्तर परसेंट": correction})
    call = replace(_handover(log, ids, services), extractor=extractor)
    await call.opening()
    await call.hear(scenario.RAMESH_REPORT)
    await call.hear(scenario.RAMESH_PENDING)
    corrected = await call.hear("नहीं, सत्तर परसेंट")  # a correction, not a bare no
    assert "70%" in plain(corrected.text)
    assert call.saved == []
    await call.hear("हाँ")
    assert log.state.notes[call.saved[0]].fields.limit.value == 70  # type: ignore[union-attr]
    assert log.state.notes[call.saved[0]].corrections == 1


async def test_a_bare_no_asks_what_is_wrong(
    log: PlantLog, ids: DemoIds, services: Services
) -> None:
    call = _handover(log, ids, services)
    await call.opening()
    await call.hear(scenario.RAMESH_REPORT)
    await call.hear(scenario.RAMESH_PENDING)
    reply = await call.hear("नहीं")
    assert call.stage == Stage.CORRECT
    assert "क्या बदलूँ" in reply.text


async def test_nothing_to_report_is_recorded(
    log: PlantLog, ids: DemoIds, services: Services
) -> None:
    call = _handover(log, ids, services, machine=5)
    await call.opening()
    reply = await call.hear("कुछ नहीं, सब ठीक")
    assert reply.end
    assert len(log.state.nothing_to_report) == 1


async def test_open_issues_are_read_out_first_and_carried_forward(
    log: PlantLog, ids: DemoIds, services: Services
) -> None:
    call = _handover(log, ids, services, machine=1, person="prakash")
    opening = await call.opening()
    assert call.stage == Stage.ISSUES
    assert "भाप" in opening.text  # the steam leak, in the operator's own words
    after = await call.hear("हाँ, वैसा ही है")
    issue = log.state.open_issues(ids.machines[1])[0]
    assert issue.carried_forward
    assert call.stage == Stage.CAPTURE
    assert "और कुछ" in after.text


async def test_a_fixed_safety_issue_waits_for_sign_off(
    log: PlantLog, ids: DemoIds, services: Services
) -> None:
    open_issue = log.state.open_issues(ids.machines[1])[0]
    call = _handover(log, ids, services, machine=1, person="prakash")
    await call.opening()
    await call.hear("गैस्केट बदल दिया, ठीक हो गया")
    issue = log.state.issues[open_issue.issue_id]
    assert issue.status == "resolved"  # not closed until a supervisor signs off
    assert log.state.open_issues(ids.machines[1]) == []


async def test_an_unfinished_draft_is_logged_as_abandoned(
    log: PlantLog, ids: DemoIds, services: Services
) -> None:
    call = _handover(log, ids, services)
    await call.opening()
    await call.hear(scenario.RAMESH_REPORT)
    await call.close("operator walked away")
    abandoned, _ = log.state.abandoned[0]
    assert abandoned.draft is not None
    assert abandoned.draft.problem == Phrase(src="बेयरिंग गरम हो रहा है", en="bearing overheating")


async def test_silence_is_asked_again_then_given_up_on(
    log: PlantLog, ids: DemoIds, services: Services
) -> None:
    call = _handover(log, ids, services)
    await call.opening()
    for _ in range(2):
        assert not (await call.hear("")).end
    assert (await call.hear("")).end


async def _saved_m4_note(log: PlantLog, ids: DemoIds, services: Services) -> None:
    call = _handover(log, ids, services)
    await call.opening()
    for line in (
        scenario.RAMESH_REPORT,
        scenario.RAMESH_PENDING,
        scenario.RAMESH_CONFIRM,
        scenario.RAMESH_DONE,
    ):
        await call.hear(line)


def _briefing(
    log: PlantLog, ids: DemoIds, services: Services, machine: int = 4, person: str = "selvi"
) -> BriefingCall:
    return BriefingCall(
        log,
        services.decider,
        services.renderer,
        services.recaller,
        machine_id=ids.machines[machine],
        person_id=ids.people[person],
        channel="simulator",
    )


async def test_briefing_is_in_the_listeners_language_and_acknowledged_by_teach_back(
    log: PlantLog, ids: DemoIds, services: Services, clock: Clock
) -> None:
    await _saved_m4_note(log, ids, services)
    clock.to(6, 5)
    call = _briefing(log, ids, services)
    opening = await call.opening()
    shown = plain(opening.text)
    assert "பேரிங் சூடாகிறது" in shown
    assert "60%" in shown
    assert "ஸ்பீடு எவ்வளவு வரைக்கும்" in shown
    assert "Selvi" in shown  # greeted by name
    done = await call.hear(scenario.SELVI_TEACH_BACK)
    assert done.end
    assert "சேஃப்னு அர்த்தம் இல்ல" in done.text
    ack, _ = next(iter(log.state.acks.values()))
    assert ack.method == "teach_back"
    assert ack.shift_id.endswith("-A")


async def test_a_wrong_limit_is_not_an_acknowledgement(
    log: PlantLog, ids: DemoIds, services: Services, clock: Clock
) -> None:
    await _saved_m4_note(log, ids, services)
    clock.to(6, 5)
    call = _briefing(log, ids, services)
    await call.opening()
    again = await call.hear("எழுபது சதவீதம்")  # seventy: wrong
    assert "அதிகபட்சம்" in again.text
    assert not log.state.acks
    gave_up = await call.hear("எண்பது")
    assert gave_up.end
    assert not log.state.acks


async def test_original_recording_can_be_replayed(
    log: PlantLog, ids: DemoIds, services: Services, clock: Clock
) -> None:
    clock.to(6, 5)
    call = _briefing(log, ids, services, machine=1, person="murugan")
    await call.opening()
    reply = await call.hear("ஒரிஜினல்")
    assert "அசல்" in reply.text
    assert not reply.end


async def test_escalation_call_taken_and_declined(
    log: PlantLog, ids: DemoIds, services: Services, clock: Clock
) -> None:
    clock.to(6, 15, 10)
    call_id = (await tick(log, BrowserDialer(), "browser")).placed[0]
    call = EscalationCall(log, services.decider, services.renderer, call_id)
    opening = await call.opening()
    shown = plain(opening.text)
    assert "Machine 1" in shown
    assert "2 bar" in shown
    assert "Prakash Yadav" in shown
    taken = await call.hear("yes")
    assert taken.end
    assert call.outcome == "taken"
    assert log.state.taken


async def test_escalation_call_unclear_twice_ends_without_taking(
    log: PlantLog, ids: DemoIds, services: Services, clock: Clock
) -> None:
    clock.to(6, 15, 10)
    call_id = (await tick(log, BrowserDialer(), "browser")).placed[0]
    call = EscalationCall(log, services.decider, services.renderer, call_id)
    await call.opening()
    assert not (await call.hear("hello? who is this")).end
    assert (await call.hear("what")).end
    assert call.outcome == "unclear"
    assert not log.state.taken


async def test_a_plain_yes_to_teach_back_is_not_a_miss(
    log: PlantLog, ids: DemoIds, services: Services, clock: Clock
) -> None:
    await _saved_m4_note(log, ids, services)
    clock.to(6, 5)
    call = _briefing(log, ids, services)
    await call.opening()
    nudge = await call.hear("ஆமா")
    assert "நம்பர் மட்டும்" in nudge.text  # asks for just the number
    assert not log.state.acks
    done = await call.hear("ஆமா, புரிஞ்சுது")
    assert done.end
    ack, _ = next(iter(log.state.acks.values()))
    assert ack.method == "voice"


async def test_off_topic_speech_is_answered_not_misheard(
    log: PlantLog, ids: DemoIds, services: Services
) -> None:
    call = _handover(log, ids, services)
    await call.opening()
    reply = await call.hear("aaj canteen mein kya bana hai")
    assert "हैंडओवर" in reply.text
    assert "सुनाई नहीं" not in reply.text
    assert not reply.end


async def test_repair_advice_is_refused(log: PlantLog, ids: DemoIds, services: Services) -> None:
    call = _handover(log, ids, services)
    await call.opening()
    reply = await call.hear("bearing kaise theek karu?")
    assert "सलाह" in reply.text
    assert not log.state.notes or all(
        n.machine_id != ids.machines[4]
        for n in log.state.notes.values()
        if n.session_id == call.session_id
    )


async def test_the_handover_can_be_given_in_english(
    log: PlantLog, ids: DemoIds, services: Services
) -> None:
    from paali.domain.model import Language

    call = _handover(log, ids, services)
    call.language_override = Language.ENGLISH
    opening = await call.opening()
    assert opening.text.startswith("Hi Ramesh!")


async def test_the_call_repeats_on_request(
    log: PlantLog, ids: DemoIds, services: Services, clock: Clock
) -> None:
    clock.to(6, 15, 10)
    call_id = (await tick(log, BrowserDialer(), "browser")).placed[0]
    call = EscalationCall(log, services.decider, services.renderer, call_id)
    opening = await call.opening()
    assert "automated safety call" in plain(opening.text)
    again = await call.hear("repeat")
    assert "Machine 1" in plain(again.text)
    assert not again.end
