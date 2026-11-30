"""A complete shift change, run without a phone: the simulator's engine and an end-to-end test.

The same conversations, scheduler and log the voice agent uses; text stands in for speech
and a movable clock stands in for waiting. Every line said is passed to `out`, so the
simulator prints it and the tests read it.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from paali.conversation.base import Conversation, Reply
from paali.conversation.briefing import BriefingCall
from paali.conversation.escalation_call import EscalationCall
from paali.conversation.handover import HandoverCall
from paali.demo import scenario
from paali.demo.seed import DemoIds, demo_start, seed_plant
from paali.domain.model import Language
from paali.escalation.dialer import BrowserDialer
from paali.escalation.scheduler import TickResult, tick
from paali.language.marks import display
from paali.log.plantlog import PlantLog
from paali.log.store import Store
from paali.render.after import after_note
from paali.services import Services
from paali.views.ladder import watchdog

Out = Callable[[str, str], None]  # (who, line)


@dataclass
class Clock:
    """Plant time that only moves when told to."""

    at: datetime

    def __call__(self) -> datetime:
        return self.at

    def to(self, hh: int, mm: int, ss: int = 0) -> None:
        moved = self.at.replace(hour=hh, minute=mm, second=ss)
        self.at = moved if moved >= self.at else moved + timedelta(days=1)


@dataclass
class ShiftReport:
    ids: DemoIds
    saved_notes: list[str] = field(default_factory=lambda: [])
    acknowledged: list[str] = field(default_factory=lambda: [])
    ticks: list[TickResult] = field(default_factory=lambda: [])
    call_outcome: str | None = None
    broken_at: int | None = None
    breaches: int = 0


async def _talk(conversation: Conversation, who: str, lines: list[str], out: Out) -> list[Reply]:
    replies = [await conversation.opening()]
    out("Paali", display(replies[-1].text, replies[-1].language))
    for line in lines:
        if replies[-1].end:
            break
        out(who, line)
        replies.append(await conversation.hear(line))
        reply = replies[-1]
        if reply.play:
            out("Paali", f"[plays the original recording: {len(reply.play)} clip(s)]")
        if reply.text:
            out("Paali", display(reply.text, reply.language))
    return replies


async def run_shift(
    store: Store, plant_id: str, services: Services, today: datetime, out: Out
) -> ShiftReport:
    clock = Clock(demo_start(today.date()))
    ids = await seed_plant(store, plant_id, clock(), sandbox=False)
    log = await PlantLog.load(store, plant_id, clock)
    report = ShiftReport(ids)
    renderer = services.renderer

    out("—", "05:45 · Night shift C is ending. Ramesh hands over machine 4 (stenter), in Hindi.")
    clock.to(5, 45)
    handover = HandoverCall(
        log,
        services.extractor,
        services.decider,
        renderer,
        services.recaller,
        machine_id=ids.machines[4],
        person_id=ids.people["ramesh"],
        channel="simulator",
    )
    await _talk(
        handover,
        "Ramesh",
        [
            scenario.RAMESH_REPORT,
            scenario.RAMESH_PENDING,
            scenario.RAMESH_CONFIRM,
            scenario.RAMESH_QUESTION,
            scenario.RAMESH_DONE,
        ],
        out,
    )
    report.saved_notes = list(handover.saved)
    for note_id in handover.saved:
        await after_note(log, note_id, renderer, services.reviewer, services.reviewer_name)
        note = log.state.notes[note_id]
        out(
            "—",
            f"Saved as {note.note_class.label}; rendered in {_langs(note.renderings)}; "
            f"review: {note.review.verdict if note.review else 'none'}.",
        )

    out("—", "06:05 · Shift A has started. Selvi hears machine 4's notes in Tamil.")
    clock.to(6, 5)
    briefing = BriefingCall(
        log,
        services.decider,
        renderer,
        services.recaller,
        machine_id=ids.machines[4],
        person_id=ids.people["selvi"],
        channel="simulator",
    )
    await _talk(briefing, "Selvi", [scenario.SELVI_TEACH_BACK], out)
    report.acknowledged = list(briefing.acknowledged)

    out("—", "Nobody hears machine 1's steam leak note. The window closes at 06:15.")
    dialer = BrowserDialer()
    clock.to(6, 15, 30)
    result = await tick(log, dialer, "browser")
    report.ticks.append(result)
    for call_id in result.placed:
        call = log.state.calls[call_id]
        out(
            "—",
            f"06:15 · Calling {_who(log, call.person_id)} (attempt {call.attempt}). No answer.",
        )
    clock.to(6, 18, 0)
    report.ticks.append(await tick(log, dialer, "browser"))  # the unanswered call times out
    clock.to(6, 21, 5)
    result = await tick(log, dialer, "browser")
    report.ticks.append(result)
    for call_id in result.placed:
        call = log.state.calls[call_id]
        out(
            "—",
            f"06:21 · Calling {_who(log, call.person_id)} again (attempt {call.attempt}). "
            "He answers.",
        )
        conversation = EscalationCall(log, services.decider, renderer, call_id)
        await _talk(conversation, "Karthik", [scenario.KARTHIK_TAKES], out)
        report.call_outcome = conversation.outcome

    clock.to(6, 30)
    report.ticks.append(await tick(log, dialer, "browser"))
    report.breaches = len(watchdog(log.state, clock()))
    report.broken_at = await store.verify(plant_id)
    state = log.state
    out(
        "—",
        f"06:30 · Ladder: {len(state.calls)} call(s), plant head not called. "
        f"Watchdog breaches: {report.breaches}. "
        f"Chain: {'intact' if report.broken_at is None else f'broken at {report.broken_at}'} "
        f"({state.head_seq} events, head {state.head_hash[:12]}…).",
    )
    return report


def _who(log: PlantLog, person_id: str) -> str:
    return log.state.people[person_id].name


def _langs(renderings: Mapping[Language, object]) -> str:
    return ", ".join(sorted(language.value for language in renderings))
