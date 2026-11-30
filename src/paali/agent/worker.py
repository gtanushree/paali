"""The LiveKit worker: plumbing between a room and a conversation state machine.

    uv run paali-agent dev      # register with LiveKit Cloud and take sessions
    uv run paali-agent start    # production

The server creates each room and dispatches this agent with signed metadata saying which
plant, machine, person and flow it is for; the browser cannot choose them. Handover and
briefing sessions are push-to-talk: the client calls `start_turn` / `end_turn` /
`cancel_turn` over RPC. Escalation calls are phone calls (or the browser demo's "phone") and
end turns on Sarvam's VAD. Nothing Paali says comes from a model: every reply is the
conversation's code-written line, rendered for speech.
"""

import asyncio
import json
import logging
import os
from collections.abc import Awaitable, Callable, Coroutine
from contextlib import AsyncExitStack
from typing import Any

os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")

from livekit import api, rtc
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, StopResponse, cli, llm
from livekit.agents.metrics import EOUMetrics, TTSMetrics
from livekit.agents.voice import MetricsCollectedEvent, SpeechHandle, room_io
from livekit.agents.voice.room_io.types import NoiseCancellationParams
from livekit.plugins import noise_cancellation

from paali.agent.capture import TurnRecorder, wav_frames
from paali.agent.voice import build_stt, build_tts, keyterms
from paali.conversation.base import Conversation, Reply
from paali.conversation.briefing import BriefingCall
from paali.conversation.escalation_call import EscalationCall
from paali.conversation.handover import HandoverCall
from paali.domain.events import EscalationCallOutcome
from paali.domain.model import Language
from paali.escalation.dialer import ESCALATION_FLOW
from paali.language.fillers import Fillers
from paali.language.marks import display, speech
from paali.language.replies import Reply as Said
from paali.language.replies import nothing_more, words, yes_no
from paali.log.audio import AudioStore
from paali.log.plantlog import PlantLog
from paali.log.store import open_store
from paali.render.after import after_note
from paali.services import Services, live
from paali.settings import get_settings
from paali.understand.subtitle import Subtitles

logger = logging.getLogger("paali.agent")
STATE_TOPIC = "paali.state"
PUSH_TO_TALK_FLOWS = ("handover", "briefing")

settings = get_settings()
server = AgentServer(
    ws_url=settings.livekit_url,
    api_key=settings.livekit_api_key.get_secret_value(),
    api_secret=settings.livekit_api_secret.get_secret_value(),
    # Warm processes, so several judges starting at once don't wait on imports.
    num_idle_processes=3,
)

Publish = Callable[[dict[str, Any]], Coroutine[None, None, None]]


class ScriptedAgent(Agent):
    """Says what the conversation decides; has no conversation logic of its own."""

    def __init__(
        self,
        conversation: Conversation,
        audio: AudioStore,
        publish: Publish,
        end_session: Callable[[], Awaitable[None]],
    ) -> None:
        super().__init__(instructions="Paali scripted session: no model replies.")
        self.conversation = conversation
        self.pending_audio: str | None = None
        self._fillers = Fillers(conversation.language)
        self._expects = "speech"
        self._line = 0
        self._subtitler: Subtitler | None = None
        self._audio = audio
        self._publish = publish
        self._end_session = end_session
        self._tasks: set[asyncio.Task[None]] = set()

    async def on_enter(self) -> None:
        await self.speak(await self.conversation.opening())

    async def on_user_turn_completed(
        self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage
    ) -> None:
        await self.respond(new_message.text_content or "")
        raise StopResponse  # replies come from the conversation, never a model

    def subtitle_with(self, subtitler: "Subtitler") -> None:
        self._subtitler = subtitler

    def _next_line(self) -> int:
        self._line += 1
        return self._line

    def _subtitle(self, line: int, text: str) -> None:
        if self._subtitler is not None and text.strip():
            self._spawn(self._subtitler.send(line, text, self.conversation.language))

    async def respond(self, text: str) -> None:
        audio, self.pending_audio = self.pending_audio, None
        line = self._next_line()
        await self._publish({"id": line, "heard": text})
        self._subtitle(line, text)
        if text.strip() and self._expects == "speech":
            # The operator described something: acknowledge at once, as a person would,
            # while the fields are pulled out (about a second).
            self.session.say(self._fillers.next(), add_to_chat_ctx=False)
        await self.speak(await self.conversation.hear(text, audio))

    async def speak(self, reply: Reply) -> None:
        self._expects = reply.expects
        line = self._next_line()
        shown = display(reply.text, reply.language)
        self._subtitle(line, shown)
        await self._publish(
            {
                "id": line,
                "said": shown,
                "language": reply.language.value,
                "show": reply.show,
                "end": reply.end,
            }
        )
        handle: SpeechHandle | None = None
        for digest in reply.play:
            data = self._audio.get(digest)
            if data:
                handle = self.session.say("…", audio=wav_frames(data), add_to_chat_ctx=False)
        if reply.text:
            handle = self.session.say(speech(reply.text, reply.language), add_to_chat_ctx=False)
        if reply.end:
            self._spawn(self._finish(handle))

    async def _finish(self, handle: SpeechHandle | None) -> None:
        if handle is not None:
            await handle.wait_for_playout()
        await self._end_session()

    def _spawn(self, work: Coroutine[None, None, None]) -> None:
        task = asyncio.create_task(work)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)


class Subtitler:
    """English subtitles for the people watching a session (judges, a supervisor's screen).

    Machine-translated after the line is said, so it never delays the voice and never feeds
    back into the record: the note, its read-back and its renderings stay as they are.
    """

    def __init__(self, subtitles: Subtitles, publish: Publish) -> None:
        self._subtitles = subtitles
        self._publish = publish

    async def send(self, line: int, text: str, language: Language) -> None:
        if language == Language.ENGLISH:
            return
        english = _short_reply(text) or await self._subtitles.english(text, language)
        if english:
            await self._publish({"subtitle": english, "for": line})


def _short_reply(text: str) -> str | None:
    """Short replies are what Paali already recognises by keyword; subtitle them from that,
    not from a translator that reads "बस" (that's all) as "yes"."""
    if len(words(text)) > 3:
        return None
    if nothing_more(text) and yes_no(text) != Said.NO:
        return "That's all."
    match yes_no(text):
        case Said.YES:
            return "Yes."
        case Said.NO:
            return "No."
        case _:
            return None


def log_metrics(event: MetricsCollectedEvent) -> None:
    """Where each turn's time goes, checked against the latency budget."""
    m = event.metrics
    if isinstance(m, EOUMetrics):
        logger.info(
            "turn eou=%.0fms transcript=%.0fms script=%.0fms",
            m.end_of_utterance_delay * 1000,
            m.transcription_delay * 1000,
            m.on_user_turn_completed_delay * 1000,
        )
    elif isinstance(m, TTSMetrics):
        logger.info("tts ttfb=%.0fms", m.ttfb * 1000)


def noise_filter(params: NoiseCancellationParams) -> rtc.NoiseCancellationOptions | None:
    if params.participant.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP:
        return noise_cancellation.BVCTelephony() if settings.telephony_noise_cancellation else None
    return noise_cancellation.BVC() if settings.browser_noise_cancellation else None


def register_push_to_talk(
    ctx: JobContext, session: AgentSession[None], agent: ScriptedAgent, recorder: TurnRecorder
) -> None:
    local = ctx.room.local_participant

    async def start_turn(_: rtc.RpcInvocationData) -> str:
        session.interrupt()
        session.clear_user_turn()
        recorder.start()
        session.input.set_audio_enabled(True)
        return "ok"

    async def end_turn(_: rtc.RpcInvocationData) -> str:
        session.input.set_audio_enabled(False)
        agent.pending_audio = recorder.stop()
        # Sarvam answers a flush with the final at once; the wait only bounds a slow final
        # (Tamil can take several seconds), which would otherwise be cut to its first words.
        transcript = await session.commit_user_turn(transcript_timeout=10.0, stt_flush_duration=0.5)
        if not transcript.strip():
            await agent.respond("")  # nothing heard: the conversation asks again
        return "ok"

    async def cancel_turn(_: rtc.RpcInvocationData) -> str:
        session.input.set_audio_enabled(False)
        recorder.stop()
        session.clear_user_turn()
        return "ok"

    local.register_rpc_method("start_turn", start_turn)
    local.register_rpc_method("end_turn", end_turn)
    local.register_rpc_method("cancel_turn", cancel_turn)


async def dial_supervisor(ctx: JobContext, log: PlantLog, call_id: str) -> bool:
    """Ring the escalation contact over SIP; policy is checked again right before dialling."""
    call = log.state.calls[call_id]
    phone = await log.store.phone(log.plant_id, call.person_id)
    if not phone or not settings.may_dial(phone) or not settings.sip_outbound_trunk_id:
        await log.record(
            EscalationCallOutcome(call_id=call_id, outcome="refused_by_policy"), actor="agent"
        )
        return False
    try:
        await ctx.api.sip.create_sip_participant(
            api.CreateSIPParticipantRequest(
                sip_trunk_id=settings.sip_outbound_trunk_id,
                sip_call_to=phone,
                room_name=ctx.room.name,
                participant_identity=f"contact-{call.person_id}",
                wait_until_answered=True,
            )
        )
    except api.SipCallError as error:
        busy = error.sip_status_code == 486
        await log.record(
            EscalationCallOutcome(
                call_id=call_id,
                outcome="busy" if busy else "no_answer",
                detail=f"SIP {error.sip_status_code}",
            ),
            actor="agent",
        )
        return False
    return True


def build_conversation(
    flow: str, meta: dict[str, Any], log: PlantLog, services: Services
) -> Conversation:
    renderer = services.renderer
    if flow == "handover":
        return HandoverCall(
            log,
            services.extractor,
            services.decider,
            renderer,
            services.recaller,
            machine_id=meta["machine_id"],
            person_id=meta["person_id"],
            session_id=meta["session_id"],
            language_override=_language(meta),
        )
    if flow == "briefing":
        return BriefingCall(
            log,
            services.decider,
            renderer,
            services.recaller,
            machine_id=meta["machine_id"],
            person_id=meta["person_id"],
            session_id=meta["session_id"],
            language_override=_language(meta),
        )
    if flow == ESCALATION_FLOW:
        return EscalationCall(log, services.decider, renderer, meta["call_id"])
    raise ValueError(f"unknown flow {flow!r}")


def _language(meta: dict[str, Any]) -> Language | None:
    value = meta.get("language")
    return Language(value) if value in {lang.value for lang in Language} else None


@server.rtc_session(agent_name=settings.agent_name)
async def entrypoint(ctx: JobContext) -> None:
    meta: dict[str, Any] = json.loads(ctx.job.metadata or "{}")
    flow = str(meta.get("flow", ""))
    resources = AsyncExitStack()
    store = await resources.enter_async_context(open_store(settings.db_path))
    log = await PlantLog.load(store, meta["plant_id"])
    services = live(settings)
    audio = AudioStore(settings.audio_dir)
    push_to_talk = flow in PUSH_TO_TALK_FLOWS

    dialled = flow == ESCALATION_FLOW and bool(meta.get("dial"))
    if dialled and not await dial_supervisor(ctx, log, meta["call_id"]):
        await resources.aclose()
        ctx.shutdown(reason="call not connected")
        return
    participant = await ctx.wait_for_participant()

    conversation = build_conversation(flow, meta, log, services)
    language = conversation.language
    names = [m.label(language) for m in log.state.machines.values()]
    stt = build_stt(settings, language, push_to_talk, keyterms(language, names))
    session: AgentSession[None] = AgentSession(
        stt=stt,
        tts=build_tts(settings, language),
        vad=None,
        turn_handling={"turn_detection": "manual"}
        if push_to_talk
        else {
            "turn_detection": "stt",
            "endpointing": {"min_delay": 0.1},
            "interruption": {"min_words": 2},
        },
        aec_warmup_duration=None,
    )
    session.on("metrics_collected", log_metrics)

    async def publish(state: dict[str, Any]) -> None:
        try:
            await ctx.room.local_participant.send_text(json.dumps(state), topic=STATE_TOPIC)
        except Exception:  # the screen strip is a nicety; never let it break a session
            logger.warning("state_publish_failed")

    async def end_session() -> None:
        session.shutdown()
        await ctx.delete_room()
        ctx.shutdown(reason="conversation complete")

    async def wrap_up() -> None:
        try:
            await conversation.close("session ended")
            if isinstance(conversation, HandoverCall):
                for note_id in conversation.saved:
                    await after_note(
                        log, note_id, services.renderer, services.reviewer, services.reviewer_name
                    )
        finally:
            await resources.aclose()

    recorder = TurnRecorder(audio)
    if push_to_talk:
        recorder.attach(participant)
    resources.push_async_callback(recorder.close)
    agent = ScriptedAgent(conversation, audio, publish, end_session)
    machines = [m.label(Language.ENGLISH) for m in log.state.machines.values()]
    agent.subtitle_with(Subtitler(Subtitles(settings, machines), publish))
    ctx.add_shutdown_callback(wrap_up)  # the job ends only after the after-call work is written
    if push_to_talk:
        # Registered before the session starts, so a press can never reach an agent that
        # does not yet know what to do with it.
        register_push_to_talk(ctx, session, agent, recorder)

    await session.start(
        agent=agent,
        room=ctx.room,
        room_options=room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(noise_cancellation=noise_filter),
            participant_identity=participant.identity,
        ),
    )
    if push_to_talk:
        session.input.set_audio_enabled(False)
    await publish({"ready": True})


def main() -> None:
    cli.run_app(server)


if __name__ == "__main__":
    main()
