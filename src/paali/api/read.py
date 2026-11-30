"""What the screens read: the floor, the console's "now", and one issue in full.

Plain dictionaries built from the plant state. Text that came from templates is rendered for
display (digits, not words). Phone numbers never appear here.
"""

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from paali.domain.events import Event
from paali.domain.model import Language, NoteClass, Phrase
from paali.language import lines_for
from paali.language.marks import display
from paali.views.ladder import ladder, watchdog
from paali.views.measures import measures
from paali.views.plant import Issue, Note, PlantState

EN = lines_for(Language.ENGLISH)


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment else None


def _local(state: PlantState, moment: datetime) -> str:
    return moment.astimezone(ZoneInfo(state.plant.timezone)).strftime("%H:%M")


def _phrase_en(value: object) -> str | None:
    if isinstance(value, Phrase):
        return value.en
    return "nothing" if value == "none" else None


def _summary(state: PlantState, issue: Issue) -> dict[str, Any]:
    note = state.latest_note(issue)
    limit = note.fields.limit
    person = state.people.get(note.person_id)
    return {
        "issue_id": issue.issue_id,
        "machine_id": issue.machine_id,
        "class": issue.note_class.label,
        "status": issue.status,
        "problem": _phrase_en(note.fields.problem),
        "action": _phrase_en(note.fields.action),
        "pending": _phrase_en(note.fields.pending),
        "state": EN.state(note.fields.state) if note.fields.state else None,
        "limit": display(EN.limit(limit), Language.ENGLISH) if limit else None,
        "hazards": [EN.hazard(h) for h in note.fields.hazards],
        "logged_by": person.name if person else None,
        "logged_in": note.language.value,
        "logged_at": _iso(note.at),
        "logged_local": _local(state, note.at),
        "opened_at": _iso(issue.opened_at),
        "needs_review": bool(note.review and note.review.verdict == "needs_review"),
    }


def _status(state: PlantState, machine_id: str, now: datetime) -> str:
    shift = state.incoming_shift(now)
    deadline = state.ack_deadline(shift)
    waiting = state.unacknowledged(shift, machine_id)
    if waiting:
        if now >= deadline:
            taken = all((i.issue_id, shift.id) in state.taken for i in waiting)
            return "taken" if taken else "escalating"
        return "awaiting_ack"
    open_issues = state.open_issues(machine_id)
    if any(i.note_class == NoteClass.SAFETY_CRITICAL for i in open_issues):
        return "acknowledged"
    if any(i.note_class == NoteClass.PENDING for i in open_issues):
        return "pending"
    return "info" if open_issues else "clear"


def floor(state: PlantState, now: datetime) -> dict[str, Any]:
    plant = state.plant
    current = state.current_shift(now)
    incoming = state.incoming_shift(now)
    machines: list[dict[str, Any]] = []
    for m in sorted(state.machines.values(), key=lambda m: m.number):
        open_issues = state.open_issues(m.machine_id)
        handovers = [
            s.started_at
            for s in state.sessions.values()
            if s.machine_id == m.machine_id and s.flow == "handover"
        ] + [at for e, at in state.nothing_to_report if e.machine_id == m.machine_id]
        acked: list[dict[str, Any]] = []
        for issue in open_issues:
            found = state.acks.get((issue.issue_id, incoming.id))
            if found and found[0].person_id in state.people:
                ack, at = found
                acked.append(
                    {
                        "issue_id": issue.issue_id,
                        "by": state.people[ack.person_id].name,
                        "at": _local(state, at),
                    }
                )
        machines.append(
            {
                "machine_id": m.machine_id,
                "number": m.number,
                "name": {k.value: v for k, v in m.name.items()},
                "line_id": m.line_id,
                "status": _status(state, m.machine_id, now),
                "issues": [_summary(state, i) for i in open_issues],
                "acknowledged": acked,
                "last_handover": _local(state, max(handovers)) if handovers else None,
            }
        )
    return {
        "plant": {
            "plant_id": state.plant_id,
            "name": plant.name,
            "city": plant.city,
            "sandbox": plant.sandbox,
            "timezone": plant.timezone,
        },
        "clock": {
            "now": now.isoformat(),
            "local": now.astimezone(ZoneInfo(plant.timezone)).strftime("%H:%M:%S"),
            "current_shift": current.name,
            "incoming_shift": incoming.name,
            "incoming_starts": _local(state, incoming.starts_at),
            "incoming_starts_at": incoming.starts_at.isoformat(),
            "deadline": _iso(state.ack_deadline(incoming)),
            "deadline_local": _local(state, state.ack_deadline(incoming)),
        },
        "lines": [{"line_id": k, "name": v.name} for k, v in sorted(state.lines.items())],
        "machines": machines,
        "people": [
            {
                "person_id": p.person_id,
                "name": p.name,
                "role": p.role.value,
                "language": p.language.value,
                "shifts": list(p.shifts),
                "lines": list(p.lines),
            }
            for p in state.people.values()
        ],
    }


def now_view(state: PlantState, now: datetime) -> dict[str, Any]:
    shift = state.incoming_shift(now)
    deadline = state.ack_deadline(shift)
    waiting: list[dict[str, Any]] = []
    for issue in state.issues.values():
        if not state.needs_ack(issue, shift):
            continue
        ack = state.acks.get((issue.issue_id, shift.id))
        taken = state.taken.get((issue.issue_id, shift.id))
        machine = state.machines[issue.machine_id]
        waiting.append(
            {
                **_summary(state, issue),
                "machine": {"number": machine.number, "name": machine.label(Language.ENGLISH)},
                "acknowledged": (
                    {
                        "by": state.people[ack[0].person_id].name,
                        "method": ack[0].method,
                        "at": _local(state, ack[1]),
                        "minutes_after_start": round(
                            (ack[1] - shift.starts_at) / timedelta(minutes=1)
                        ),
                    }
                    if ack and ack[0].person_id in state.people
                    else None
                ),
                "taken": (
                    {"by": state.people[taken[0].person_id].name, "at": _local(state, taken[1])}
                    if taken and taken[0].person_id in state.people
                    else None
                ),
                "ladder": [
                    {
                        "rung": step.rung,
                        "at": _local(state, step.at),
                        "person": step.person.name if step.person else None,
                        "role": state.plant.ladder[step.rung].role.value,
                        "calls": [
                            {
                                "call_id": c.call_id,
                                "attempt": c.attempt,
                                "placed": _local(state, c.placed_at),
                                "outcome": c.outcome,
                            }
                            for c in step.calls
                        ],
                    }
                    for step in ladder(state, issue, shift)
                ],
            }
        )
    waiting.sort(key=lambda w: (w["acknowledged"] is not None, w["machine"]["number"]))
    ringing = [
        {
            "call_id": c.call_id,
            "person": state.people[c.person_id].name,
            "role": state.people[c.person_id].role.value,
            "attempt": c.attempt,
            "placed_at": _iso(c.placed_at),
            "issues": [_summary(state, state.issues[i]) for i in c.issue_ids],
        }
        for c in state.calls.values()
        if c.outcome is None and c.channel == "browser"
    ]
    phone_calls = [
        {
            "call_id": c.call_id,
            "person": state.people[c.person_id].name,
            "attempt": c.attempt,
            "placed_at": _iso(c.placed_at),
            "outcome": c.outcome,
            "issues": [_summary(state, state.issues[i]) for i in c.issue_ids],
        }
        for c in sorted(state.calls.values(), key=lambda c: c.placed_at, reverse=True)[:1]
        if c.channel == "sip"
    ]
    week = measures(state, now - timedelta(days=7), now)
    return {
        "shift": shift.name,
        "shift_starts": _local(state, shift.starts_at),
        "deadline": deadline.isoformat(),
        "deadline_local": _local(state, deadline),
        "window_closed": now >= deadline,
        "waiting": waiting,
        "ringing": ringing,
        "phone_calls": phone_calls,
        "breaches": [b.__dict__ for b in watchdog(state, now)],
        "measures": week.__dict__,
        "chain": {"events": state.event_count, "head": state.head_hash},
    }


def _note(state: PlantState, note: Note) -> dict[str, Any]:
    person = state.people.get(note.person_id)
    return {
        "note_id": note.note_id,
        "at": _iso(note.at),
        "local": _local(state, note.at),
        "by": person.name if person else None,
        "language": note.language.value,
        "class": note.note_class.label,
        "class_reasons": list(note.class_reasons),
        "fields": {
            "problem": _phrase_en(note.fields.problem),
            "action": _phrase_en(note.fields.action),
            "state": EN.state(note.fields.state) if note.fields.state else None,
            "limit": display(EN.limit(note.fields.limit), Language.ENGLISH)
            if note.fields.limit
            else None,
            "pending": _phrase_en(note.fields.pending),
            "hazards": [EN.hazard(h) for h in note.fields.hazards],
            "permit_no": note.fields.permit_no,
        },
        "transcript": list(note.transcript),
        "audio": list(note.audio),
        "readback": display(note.readback, note.language) if note.readback else None,
        "confirmed": note.confirmed,
        "corrections": note.corrections,
        "renderings": {
            lang.value: {
                "text": display(r.text, lang),
                "method": r.method,
                "glossary_ok": r.glossary_ok,
                "problems": list(r.problems),
                "review": r.review.verdict if r.review else None,
                "review_problems": list(r.review.problems) if r.review else [],
            }
            for lang, r in note.renderings.items()
        },
        "review": (
            {
                "verdict": note.review.verdict,
                "summary": note.review.summary,
                "problems": list(note.review.problems),
                "reviewer": note.review.reviewer,
            }
            if note.review
            else None
        ),
    }


def issue_detail(state: PlantState, issue_id: str) -> dict[str, Any]:
    issue = state.issues[issue_id]
    machine = state.machines[issue.machine_id]
    return {
        **_summary(state, issue),
        "machine": {
            "number": machine.number,
            "name": machine.label(Language.ENGLISH),
            "line_id": machine.line_id,
        },
        "notes": [_note(state, state.notes[n]) for n in reversed(issue.note_ids)],
        "carried_forward": [
            {"at": _local(state, at), "by": state.people[p].name}
            for at, p in issue.carried_forward
            if p in state.people
        ],
        "resolved": (
            {
                "by": state.people[issue.resolved.person_id].name,
                "how": issue.resolved.how.en if issue.resolved.how else None,
                "needs_signoff": issue.resolved.needs_signoff,
            }
            if issue.resolved and issue.resolved.person_id in state.people
            else None
        ),
        "closed_at": _iso(issue.closed_at),
    }


def history(state: PlantState, machine_id: str) -> list[dict[str, Any]]:
    issues = sorted(
        (i for i in state.issues.values() if i.machine_id == machine_id and i.note_ids),
        key=lambda i: i.opened_at,
        reverse=True,
    )
    return [_summary(state, i) for i in issues]


_RECORD_TYPES = {
    "note.recorded",
    "note.rendered",
    "note.reviewed",
    "issue.acknowledged",
    "issue.carried_forward",
    "issue.resolved",
    "issue.closed",
    "escalation.call_placed",
    "escalation.call_outcome",
    "escalation.taken",
    "escalation.declined",
    "memory.asked",
}
_LANGUAGE_NAMES = {"hi": "Hindi", "ta": "Tamil", "en": "English"}


def record(state: PlantState, events: list[Event], limit: int = 8) -> list[dict[str, Any]]:
    """The latest entries of the log, in plain words, with their chain hashes."""
    out: list[dict[str, Any]] = []
    for event in reversed(events):
        if event.type not in _RECORD_TYPES:
            continue
        text = _describe(state, event)
        if text is None:
            continue
        out.append(
            {
                "seq": event.seq,
                "at": event.at.astimezone(ZoneInfo(state.plant.timezone)).strftime("%H:%M:%S"),
                "text": text,
                "kind": event.type,
                "hash": f"{event.hash[:4]}…{event.hash[-4:]}",
            }
        )
        if len(out) >= limit:
            break
    return out


def _machine_label(state: PlantState, machine_id: str | None) -> str:
    machine = state.machines.get(machine_id or "")
    return f"{machine.number:02d} {machine.label(Language.ENGLISH)}" if machine else "a machine"


def _name(state: PlantState, person_id: str) -> str:
    person = state.people.get(person_id)
    return person.name.split()[0] if person else "someone"


def _describe(state: PlantState, event: Event) -> str | None:
    p = event.payload
    issue = state.issues.get(p.get("issue_id", ""))
    where = _machine_label(state, issue.machine_id if issue else p.get("machine_id"))
    match event.type:
        case "note.recorded":
            cls = NoteClass(p["note_class"]).label.replace("_", " ")
            how = "confirmed" if p.get("confirmed") else "saved for review"
            return f"Note saved · {where} · {cls} · {how} by {_name(state, p['person_id'])}"
        case "note.rendered":
            if p.get("method") == "source":
                return None
            check = "glossary check passed" if p.get("glossary_ok") else "flagged for review"
            return f"Rendered in {_LANGUAGE_NAMES.get(p['language'], p['language'])} · {check}"
        case "note.reviewed":
            subject = (
                f"{_LANGUAGE_NAMES.get(p['language'], p['language'])} translation"
                if p.get("language")
                else "note"
            )
            verdict = "verified" if p.get("verdict") == "verified" else "needs review"
            return f"Checked by Claude · {subject} {verdict}"
        case "issue.acknowledged":
            how = {"teach_back": "said the limit back", "voice": "said yes", "console": "briefed"}
            return f"Heard · {where} · {_name(state, p['person_id'])} {how.get(p['method'], '')}"
        case "issue.carried_forward":
            return f"Carried forward · {where}"
        case "issue.resolved":
            return f"Marked fixed · {where} · by {_name(state, p['person_id'])}"
        case "issue.closed":
            return f"Closed · {where}"
        case "escalation.call_placed":
            return f"Calling {_name(state, p['person_id'])} · attempt {p['attempt']}"
        case "escalation.call_outcome":
            return {
                "answered": "Call answered",
                "no_answer": "No answer",
                "busy": "Line busy",
                "failed": "Call failed",
                "refused_by_policy": "Call not allowed by policy",
            }.get(p["outcome"], p["outcome"])
        case "escalation.taken":
            return f"Taken by {_name(state, p['person_id'])} · {where}"
        case "escalation.declined":
            return f"Declined by {_name(state, p['person_id'])} · next person"
        case "memory.asked":
            return f"Machine memory · {where} · {len(p.get('matched_issue_ids', []))} match(es)"
        case _:
            return None
