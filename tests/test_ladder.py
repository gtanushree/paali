"""The escalation ladder, walked minute by minute with a fake clock."""

from paali.demo.seed import DemoIds
from paali.demo.shift import Clock
from paali.domain.events import (
    EscalationDeclined,
    EscalationTaken,
    IssueAcknowledged,
    PersonEnrolled,
)
from paali.domain.model import Language, Role
from paali.escalation.dialer import BrowserDialer
from paali.escalation.scheduler import tick
from paali.log.plantlog import PlantLog
from paali.views.ladder import watchdog

DIAL = BrowserDialer()


def _m1_issue(log: PlantLog, ids: DemoIds) -> str:
    return log.state.open_issues(ids.machines[1])[0].issue_id


async def test_nothing_is_called_before_the_window_closes(log: PlantLog, clock: Clock) -> None:
    clock.to(6, 14, 59)
    assert (await tick(log, DIAL, "browser")).placed == []


async def test_the_supervisor_is_called_at_fifteen_minutes(
    log: PlantLog, ids: DemoIds, clock: Clock
) -> None:
    clock.to(6, 15, 0)
    result = await tick(log, DIAL, "browser")
    assert len(result.placed) == 1
    call = log.state.calls[result.placed[0]]
    assert call.person_id == ids.people["karthik"]
    assert call.rung == 0
    assert call.attempt == 1
    assert _m1_issue(log, ids) in call.issue_ids
    # Idempotent: the next tick sees the call ringing and places nothing.
    assert (await tick(log, DIAL, "browser")).placed == []


async def test_no_answer_retries_then_goes_to_the_plant_head(
    log: PlantLog, ids: DemoIds, clock: Clock
) -> None:
    clock.to(6, 15)
    await tick(log, DIAL, "browser")
    clock.to(6, 17, 30)
    await tick(log, DIAL, "browser")  # the call times out: no answer
    clock.to(6, 20, 29)
    assert (await tick(log, DIAL, "browser")).placed == []  # retry waits three minutes
    clock.to(6, 20, 31)
    retry = (await tick(log, DIAL, "browser")).placed
    assert log.state.calls[retry[0]].attempt == 2
    clock.to(6, 23)
    await tick(log, DIAL, "browser")  # times out again; the supervisor's rung is spent
    clock.to(6, 25)
    head = (await tick(log, DIAL, "browser")).placed
    assert log.state.calls[head[0]].person_id == ids.people["anand"]


async def test_taking_it_stops_the_ladder(log: PlantLog, ids: DemoIds, clock: Clock) -> None:
    clock.to(6, 15)
    call_id = (await tick(log, DIAL, "browser")).placed[0]
    call = log.state.calls[call_id]
    for issue_id in call.issue_ids:
        await log.record(
            EscalationTaken(
                issue_id=issue_id,
                shift_id=call.shift_id,
                person_id=call.person_id,
                call_id=call_id,
                heard="haan",
            ),
            actor="test",
        )
    clock.to(6, 40)
    assert (await tick(log, DIAL, "browser")).placed == []
    assert watchdog(log.state, clock()) == []


async def test_declining_goes_straight_to_the_next_rung(
    log: PlantLog, ids: DemoIds, clock: Clock
) -> None:
    clock.to(6, 15)
    call_id = (await tick(log, DIAL, "browser")).placed[0]
    call = log.state.calls[call_id]
    for issue_id in call.issue_ids:
        await log.record(
            EscalationDeclined(
                issue_id=issue_id,
                shift_id=call.shift_id,
                person_id=call.person_id,
                call_id=call_id,
                heard="nahi",
            ),
            actor="test",
        )
    clock.to(6, 25)
    head = (await tick(log, DIAL, "browser")).placed
    assert log.state.calls[head[0]].person_id == ids.people["anand"]


async def test_an_acknowledged_note_is_never_escalated(
    log: PlantLog, ids: DemoIds, clock: Clock
) -> None:
    clock.to(6, 5)
    shift = log.state.incoming_shift(clock())
    await log.record(
        IssueAcknowledged(
            issue_id=_m1_issue(log, ids),
            shift_id=shift.id,
            note_id="",
            person_id=ids.people["murugan"],
            method="voice",
            heard="haan",
        ),
        actor="test",
    )
    clock.to(6, 30)
    assert (await tick(log, DIAL, "browser")).placed == []


async def test_a_spent_ladder_is_recorded_and_alarms(
    log: PlantLog, ids: DemoIds, clock: Clock
) -> None:
    for hh, mm in ((6, 15), (6, 17), (6, 20), (6, 23), (6, 25), (6, 27), (6, 30), (6, 33), (6, 36)):
        clock.to(hh, mm, 30)
        await tick(log, DIAL, "browser")
    issue = _m1_issue(log, ids)
    shift = log.state.current_shift(clock())
    assert (issue, shift.id) in log.state.exhausted
    assert any(b.issue_id == issue for b in watchdog(log.state, clock()))


async def test_the_watchdog_catches_a_ladder_with_nobody_on_it(
    log: PlantLog, ids: DemoIds, clock: Clock
) -> None:
    # Make the only supervisor work a different shift: nobody to call on shift A, and no plant head.
    await log.record(
        PersonEnrolled(
            person_id=ids.people["karthik"],
            name="Karthik R.",
            role=Role.SUPERVISOR,
            language=Language.ENGLISH,
            shifts=("B",),
        ),
        actor="test",
    )
    await log.record(
        PersonEnrolled(
            person_id=ids.people["anand"],
            name="Anand S.",
            role=Role.OPERATOR,
            language=Language.ENGLISH,
        ),
        actor="test",
    )
    clock.to(6, 20)
    result = await tick(log, DIAL, "browser")
    assert result.placed == []
    assert result.breaches or result.exhausted
