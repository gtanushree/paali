"""The Paali server: the screens' API, session tokens, and the escalation scheduler.

    uv run paali-api            # http://127.0.0.1:8080

One process owns the scheduler loop; it ticks every plant every few seconds. The try-it page
creates a sandbox plant per visitor; sandboxes ring escalation calls in the browser and can
never dial a phone. Real plants dial through the SIP trunk, behind the allowlist.
"""

import asyncio
import json
import logging
import time
import uuid
from collections import defaultdict, deque
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from livekit import api
from pydantic import BaseModel

from paali.api import read
from paali.api.access import check, sandbox_token, token_header
from paali.demo.seed import TZ, demo_ids, demo_start, seed_plant
from paali.domain.events import (
    DemoClockSet,
    EscalationCallOutcome,
    EscalationTaken,
    IssueAcknowledged,
    IssueClosed,
    NoteReclassified,
)
from paali.domain.model import Language, NoteClass, Role, new_id
from paali.escalation.dialer import ESCALATION_FLOW, BrowserDialer, Dials, SipDialer
from paali.escalation.scheduler import tick
from paali.log.audio import AudioStore
from paali.log.plantlog import PlantLog
from paali.log.store import Store, open_store, utc_now
from paali.render.note import Renderer, listeners
from paali.settings import Settings, get_settings
from paali.understand.translate import SarvamTranslator, Translates
from paali.views import shifts

logger = logging.getLogger("paali.api")
TOKEN_MINUTES = 15


class Plants:
    """One in-memory PlantLog per plant, refreshed from the shared log before each use."""

    def __init__(self, store: Store) -> None:
        self.store = store
        self._logs: dict[str, PlantLog] = {}
        self.created: dict[str, float] = {}

    async def get(self, plant_id: str) -> PlantLog:
        log = self._logs.get(plant_id)
        if log is None:
            log = await PlantLog.load(self.store, plant_id)
            if log.state.config is None:
                raise HTTPException(404, "no such plant")
            self._logs[plant_id] = log
        await log.refresh()
        return log


async def scheduler(plants: Plants, settings: Settings) -> None:
    sip: Dials = SipDialer(settings)
    browser: Dials = BrowserDialer()
    expiry = settings.sandbox_hours * 3600
    while True:
        try:
            for plant_id in await plants.store.plants():
                log = await plants.get(plant_id)
                sandbox = log.state.plant.sandbox
                # A sandbox seen first after a restart gets a fresh window from now.
                created = plants.created.setdefault(plant_id, time.time())
                if sandbox and time.time() - created > expiry:
                    continue  # an expired sandbox is left alone
                real_sip = bool(settings.sip_outbound_trunk_id) and (
                    not sandbox or settings.dials_sandbox(plant_id)
                )
                await tick(log, sip if real_sip else browser, "sip" if real_sip else "browser")
        except Exception:
            logger.exception("scheduler_tick_failed")
        await asyncio.sleep(settings.scheduler_interval_s)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    settings = get_settings()
    async with open_store(settings.db_path) as store:
        plants = Plants(store)
        app.state.plants = plants
        app.state.audio = AudioStore(settings.audio_dir)
        task = asyncio.create_task(scheduler(plants, settings))
        try:
            yield
        finally:
            task.cancel()


app = FastAPI(title="Paali", lifespan=lifespan, docs_url=None, redoc_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().origins(),
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Paali-Token"],
)

Token = Annotated[str | None, Depends(token_header)]


async def plant_for(request: Request, plant_id: str, token: str | None) -> PlantLog:
    plants: Plants = request.app.state.plants
    log = await plants.get(plant_id)
    check(plant_id, log.state.plant.sandbox, token)
    if log.state.plant.sandbox:
        created = plants.created.setdefault(plant_id, time.time())
        if time.time() - created > get_settings().sandbox_hours * 3600:
            raise HTTPException(410, "this demo plant has expired; open a fresh one")
    return log


# --- sandboxes ---------------------------------------------------------------------

_recent: dict[str, deque[float]] = defaultdict(deque)


def _allow(address: str, per_hour: int) -> bool:
    now, window = time.time(), _recent[address]
    while window and window[0] < now - 3600:
        window.popleft()
    if len(window) >= per_hour:
        return False
    window.append(now)
    return True


def _address(request: Request) -> str:
    """The visitor's address. Behind Vercel and Caddy the peer is Vercel's edge, so Vercel's own
    header comes first; without it every judge would share one rate-limit bucket."""
    for header in ("x-vercel-forwarded-for", "x-real-ip", "x-forwarded-for"):
        value = request.headers.get(header, "").split(",")[0].strip()
        if value:
            return value
    return request.client.host if request.client else "?"


@app.post("/api/sandbox")
async def create_sandbox(request: Request) -> dict[str, Any]:
    """A fresh demo plant for one visitor, its clock set to 05:40 at the end of the night shift."""
    settings = get_settings()
    if not _allow(_address(request), settings.sandboxes_per_hour):
        raise HTTPException(429, "Too many demo plants from here; try again later.")
    plants: Plants = request.app.state.plants
    plant_id = new_id("pl")
    start = demo_start(datetime.now(UTC).astimezone(ZoneInfo(TZ)).date())
    await seed_plant(plants.store, plant_id, start - timedelta(seconds=1), sandbox=True)
    offset = int((start - utc_now()).total_seconds())
    await plants.store.append(plant_id, DemoClockSet(offset_seconds=offset), "system:demo", start)
    plants.created[plant_id] = time.time()
    task = asyncio.create_task(_render_open_notes(plants, plant_id))
    _background.add(task)
    task.add_done_callback(_background.discard)
    ids = demo_ids(plant_id)
    return {"plant_id": plant_id, "token": sandbox_token(plant_id), "people": ids.people}


_background: set[asyncio.Task[None]] = set()


def _translator(settings: Settings) -> Translates:
    """Sarvam when its key is set; otherwise the demo's reviewed table, so a server started
    without keys still shows the seeded notes in every language."""
    if settings.sarvam_api_key.get_secret_value():
        return SarvamTranslator(settings)
    from paali.demo.fakes import TableTranslator
    from paali.demo.scenario import TRANSLATIONS

    return TableTranslator(TRANSLATIONS)


async def _render_open_notes(plants: Plants, plant_id: str) -> None:
    """Render the seeded open notes in every listener's language, so the console can show
    them before anyone is briefed. Best effort: a briefing renders on demand anyway."""
    try:
        log = await plants.get(plant_id)
        renderer = Renderer(_translator(get_settings()))
        for issue in list(log.state.issues.values()):
            if not issue.is_open:
                continue
            note = log.state.latest_note(issue)
            for language in sorted(listeners(log.state, note)):
                await renderer.ensure(log, note, language)
    except Exception:
        logger.exception("sandbox_render_failed")


class ClockMove(BaseModel):
    to: Literal["next_shift", "deadline", "plus"]
    minutes: int = 0


@app.post("/api/plants/{plant_id}/clock")
async def move_clock(
    request: Request, plant_id: str, move: ClockMove, token: Token
) -> dict[str, Any]:
    log = await plant_for(request, plant_id, token)
    state = log.state
    if not state.plant.sandbox:
        raise HTTPException(403, "only a demo plant's clock can be moved")
    now = log.now()
    match move.to:
        case "next_shift":
            target = state.incoming_shift(now).starts_at
            if target <= now:
                target = shifts.following(state.plant.shifts, state.plant.timezone, now).starts_at
            target += timedelta(minutes=1)
        case "deadline":
            target = state.ack_deadline(state.incoming_shift(now)) + timedelta(seconds=5)
        case _:
            target = now + timedelta(minutes=max(1, min(move.minutes, 120)))
    if target <= now:
        raise HTTPException(400, "the clock only moves forward")
    await log.record(
        DemoClockSet(offset_seconds=int((target - utc_now()).total_seconds())), "system:demo"
    )
    # Ring at once, not at the next scheduler tick, through the same dialer the scheduler uses.
    settings = get_settings()
    if settings.sip_outbound_trunk_id and settings.dials_sandbox(plant_id):
        await tick(log, SipDialer(settings), "sip")
    else:
        await tick(log, BrowserDialer(), "browser")
    return read.floor(log.state, log.now())


# --- reads -------------------------------------------------------------------------


@app.get("/api/plants/{plant_id}/floor")
async def get_floor(request: Request, plant_id: str, token: Token) -> dict[str, Any]:
    log = await plant_for(request, plant_id, token)
    return read.floor(log.state, log.now())


@app.get("/api/plants/{plant_id}/record")
async def get_record(request: Request, plant_id: str, token: Token) -> dict[str, Any]:
    log = await plant_for(request, plant_id, token)
    events = await log.store.events(plant_id, after_seq=max(0, log.state.head_seq - 200))
    return {"events": log.state.event_count, "entries": read.record(log.state, events)}


@app.get("/api/plants/{plant_id}/now")
async def get_now(request: Request, plant_id: str, token: Token) -> dict[str, Any]:
    log = await plant_for(request, plant_id, token)
    return read.now_view(log.state, log.now())


@app.get("/api/plants/{plant_id}/issues/{issue_id}")
async def get_issue(request: Request, plant_id: str, issue_id: str, token: Token) -> dict[str, Any]:
    log = await plant_for(request, plant_id, token)
    if issue_id not in log.state.issues:
        raise HTTPException(404, "no such issue")
    return read.issue_detail(log.state, issue_id)


@app.get("/api/plants/{plant_id}/machines/{machine_id}/history")
async def get_history(
    request: Request, plant_id: str, machine_id: str, token: Token
) -> list[dict[str, Any]]:
    log = await plant_for(request, plant_id, token)
    if machine_id not in log.state.machines:
        raise HTTPException(404, "no such machine")
    return read.history(log.state, machine_id)


@app.get("/api/plants/{plant_id}/audio/{digest}")
async def get_audio(request: Request, plant_id: str, digest: str, token: Token) -> Response:
    log = await plant_for(request, plant_id, token)
    owned = any(digest in n.audio for n in log.state.notes.values())
    data = request.app.state.audio.get(digest) if owned else None
    if data is None:
        raise HTTPException(404, "no such recording")
    return Response(data, media_type="audio/wav")


@app.get("/api/plants/{plant_id}/verify")
async def verify(request: Request, plant_id: str, token: Token) -> dict[str, Any]:
    log = await plant_for(request, plant_id, token)
    broken = await log.store.verify(plant_id)
    return {"intact": broken is None, "first_broken": broken, "events": log.state.event_count}


# --- voice sessions ------------------------------------------------------------------


class SessionRequest(BaseModel):
    flow: Literal["handover", "briefing"]
    machine_id: str
    person_id: str
    # Demo plants only: speak as this person in another language (a judge who has no Hindi).
    language: Language | None = None


SESSIONS_PER_HOUR = 60
VOICE_OFF = (
    "Voice is off on this server: LiveKit keys are not set "
    "(LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET in .env)."
)


async def _room(
    settings: Settings, room: str, metadata: dict[str, Any], identity: str
) -> dict[str, str]:
    if not settings.voice_ready():
        raise HTTPException(503, VOICE_OFF)
    key = settings.livekit_api_key.get_secret_value()
    secret = settings.livekit_api_secret.get_secret_value()
    async with api.LiveKitAPI(settings.livekit_url, key, secret) as lk:
        await lk.room.create_room(api.CreateRoomRequest(name=room, empty_timeout=60))
        await lk.agent_dispatch.create_dispatch(
            api.CreateAgentDispatchRequest(
                agent_name=settings.agent_name, room=room, metadata=json.dumps(metadata)
            )
        )
    token = (
        api.AccessToken(key, secret)
        .with_identity(identity)
        .with_ttl(timedelta(minutes=TOKEN_MINUTES))
        .with_grants(api.VideoGrants(room_join=True, room=room, can_publish=True))
        .to_jwt()
    )
    return {
        "url": settings.public_livekit_url or settings.livekit_url,
        "token": token,
        "room": room,
    }


@app.post("/api/plants/{plant_id}/sessions")
async def start_session(
    request: Request, plant_id: str, body: SessionRequest, token: Token
) -> dict[str, str]:
    """A room for one push-to-talk session, with the agent dispatched into it."""
    log = await plant_for(request, plant_id, token)
    if not _allow(f"session:{_address(request)}", SESSIONS_PER_HOUR):
        raise HTTPException(429, "Too many sessions from here; try again in a while.")
    state = log.state
    if body.language is not None and not state.plant.sandbox:
        raise HTTPException(403, "a person speaks their own language")
    if body.machine_id not in state.machines or body.person_id not in state.people:
        raise HTTPException(404, "no such machine or person")
    if state.people[body.person_id].role != Role.OPERATOR:
        raise HTTPException(403, "handovers are given by operators")
    session_id = new_id("s")
    metadata = {
        "flow": body.flow,
        "plant_id": plant_id,
        "session_id": session_id,
        **body.model_dump(mode="json", exclude_none=True),
    }
    joined = await _room(
        get_settings(),
        f"paali-{session_id}",
        metadata,
        f"op-{body.person_id}-{uuid.uuid4().hex[:6]}",
    )
    return {**joined, "session_id": session_id}


@app.post("/api/plants/{plant_id}/calls/{call_id}/answer")
async def answer_call(
    request: Request, plant_id: str, call_id: str, token: Token
) -> dict[str, str]:
    """The browser 'phone' picks up: the escalation call runs in a room the visitor joins."""
    log = await plant_for(request, plant_id, token)
    call = log.state.calls.get(call_id)
    if call is None or call.outcome is not None or call.channel != "browser":
        raise HTTPException(409, "this call is not ringing")
    metadata = {"flow": ESCALATION_FLOW, "plant_id": plant_id, "call_id": call_id, "dial": False}
    return await _room(get_settings(), f"paali-call-{call_id}", metadata, f"phone-{call.person_id}")


@app.post("/api/plants/{plant_id}/calls/{call_id}/ignore")
async def ignore_call(
    request: Request, plant_id: str, call_id: str, token: Token
) -> dict[str, bool]:
    log = await plant_for(request, plant_id, token)
    call = log.state.calls.get(call_id)
    if call is None or call.outcome is not None:
        raise HTTPException(409, "this call is not ringing")
    await log.record(
        EscalationCallOutcome(call_id=call_id, outcome="no_answer", detail="let it ring out"),
        "system:demo",
    )
    return {"ok": True}


# --- supervisor actions ---------------------------------------------------------------


class Action(BaseModel):
    by: str  # person id of the supervisor acting
    reason: str = ""
    person_id: str | None = None  # for an acknowledgement given on someone's behalf
    to: Literal["info", "pending", "safety_critical"] | None = None


def _supervisor(log: PlantLog, person_id: str) -> None:
    person = log.state.people.get(person_id)
    if person is None or person.role not in (Role.SUPERVISOR, Role.PLANT_HEAD, Role.ADMIN):
        raise HTTPException(403, "only a supervisor can do this")


@app.post("/api/plants/{plant_id}/issues/{issue_id}/{verb}")
async def act(
    request: Request,
    plant_id: str,
    issue_id: str,
    verb: Literal["take", "acknowledge", "close", "reclassify"],
    action: Action,
    token: Token,
) -> dict[str, Any]:
    log = await plant_for(request, plant_id, token)
    state = log.state
    issue = state.issues.get(issue_id)
    if issue is None:
        raise HTTPException(404, "no such issue")
    _supervisor(log, action.by)
    shift = state.incoming_shift(log.now())
    actor = f"person:{action.by}"
    match verb:
        case "take":
            event: Any = EscalationTaken(
                issue_id=issue_id,
                shift_id=shift.id,
                person_id=action.by,
                call_id=None,
                heard="console",
            )
        case "acknowledge":
            if not action.person_id or action.person_id not in state.people:
                raise HTTPException(400, "say whom you briefed")
            event = IssueAcknowledged(
                issue_id=issue_id,
                shift_id=shift.id,
                note_id=state.latest_note(issue).note_id,
                person_id=action.person_id,
                method="console",
                heard=action.reason or "briefed in person",
                by=action.by,
            )
        case "close":
            event = IssueClosed(
                issue_id=issue_id, machine_id=issue.machine_id, by=action.by, note=action.reason
            )
        case "reclassify":
            if action.to is None:
                raise HTTPException(400, "say which class")
            to = NoteClass[action.to.upper()]
            note = state.latest_note(issue)
            if to < note.note_class and not action.reason.strip():
                raise HTTPException(400, "lowering a class needs a reason")
            event = NoteReclassified(
                note_id=note.note_id,
                issue_id=issue_id,
                from_class=note.note_class,
                to_class=to,
                by=action.by,
                reason=action.reason,
            )
    await log.record(event, actor)
    return read.issue_detail(log.state, issue_id)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    """Up, and which keyed features this server has, so the page can say what's off."""
    return {"status": "ok", "voice": get_settings().voice_ready(), "voice_off": VOICE_OFF}


# The try-it page and console. In production Vercel serves these and rewrites /api/* here;
# locally the API serves them too, so one process is enough to try everything.
WEB = Path(__file__).resolve().parents[3] / "web"
if WEB.is_dir():
    app.mount("/", StaticFiles(directory=WEB, html=True), name="web")


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    uvicorn.run("paali.api.app:app", host=settings.host, port=settings.port, log_level="info")
