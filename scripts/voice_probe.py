"""Drive a real voice handover through LiveKit, without a phone or a browser.

    uv run python scripts/voice_probe.py                 # clean speech
    uv run python scripts/voice_probe.py --noise-db 85   # speech with synthetic machine noise

Needs the API (`uv run paali-api`) and the agent (`uv run paali-agent dev`) running. It makes
a demo plant, joins Ramesh's handover room, speaks each line (synthesised by Cartesia in a
male Hindi voice) through push-to-talk, and prints what Paali heard and said, with the time
from releasing the button to Paali's reply. The noise is synthetic (brown noise plus mains
hum and harmonics), a stand-in until recorded floor noise is in the evaluation set.
"""

import argparse
import asyncio
import json
import math
import random
import sys
import time
from array import array
from dataclasses import dataclass, field

import httpx
from livekit import rtc

from paali.demo import scenario
from paali.settings import get_settings

RATE = 16000
RAMESH_VOICE = "910fb75e-1d20-4840-ac63-ac6b26a71bdc"  # Cartesia "Dev", Hindi male
LINES = [
    scenario.RAMESH_REPORT,
    scenario.RAMESH_PENDING,
    scenario.RAMESH_CONFIRM,
    scenario.RAMESH_DONE,
]


@dataclass
class Probe:
    said: asyncio.Queue[dict[str, object]] = field(default_factory=asyncio.Queue)
    heard: list[str] = field(default_factory=list)


async def synthesise(text: str) -> bytes:
    settings = get_settings()
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            "https://api.cartesia.ai/tts/bytes",
            headers={
                "X-API-Key": settings.cartesia_api_key.get_secret_value(),
                "Cartesia-Version": "2025-04-16",
            },
            json={
                "model_id": settings.tts_model,
                "transcript": text,
                "voice": {"mode": "id", "id": RAMESH_VOICE},
                "language": "hi",
                "output_format": {"container": "raw", "encoding": "pcm_s16le", "sample_rate": RATE},
            },
        )
        response.raise_for_status()
        return response.content


def add_noise(pcm: bytes, level_db: float, speech_db: float) -> bytes:
    """Mix synthetic machine noise in at `level_db`, against speech at `speech_db` at the mic."""
    samples = array("h", pcm)
    speech_rms = math.sqrt(sum(s * s for s in samples) / max(1, len(samples))) or 1.0
    noise_rms = speech_rms * 10 ** ((level_db - speech_db) / 20)
    brown, out, rng = 0.0, array("h"), random.Random(7)
    raw: list[float] = []
    for i in range(len(samples)):
        brown = 0.98 * brown + rng.uniform(-1, 1)
        hum = sum(
            math.sin(2 * math.pi * f * i / RATE) / k for k, f in enumerate((50, 100, 150, 300), 1)
        )
        raw.append(brown * 0.3 + hum)
    scale = noise_rms / (math.sqrt(sum(r * r for r in raw) / len(raw)) or 1.0)
    for s, r in zip(samples, raw, strict=True):
        out.append(max(-32768, min(32767, int(s + r * scale))))
    return out.tobytes()


async def speak(source: rtc.AudioSource, pcm: bytes) -> None:
    chunk = RATE // 50  # 20 ms
    for start in range(0, len(pcm) // 2, chunk):
        data = pcm[start * 2 : (start + chunk) * 2]
        frame = rtc.AudioFrame(data, RATE, 1, len(data) // 2)
        await source.capture_frame(frame)
    await source.wait_for_playout()


async def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--api", default="http://127.0.0.1:8080")
    parser.add_argument("--noise-db", type=float, default=None)
    parser.add_argument(
        "--speech-db",
        type=float,
        default=85.0,
        help="speech level at the microphone; about 85 dB with a phone held close to the mouth",
    )
    args = parser.parse_args()

    async with httpx.AsyncClient(base_url=args.api, timeout=30) as api:
        sandbox = (await api.post("/api/sandbox")).json()
        headers = {"X-Paali-Token": sandbox["token"]}
        floor = (await api.get(f"/api/plants/{sandbox['plant_id']}/floor", headers=headers)).json()
        machine = next(m for m in floor["machines"] if m["number"] == 4)
        joined = (
            await api.post(
                f"/api/plants/{sandbox['plant_id']}/sessions",
                json={
                    "flow": "handover",
                    "machine_id": machine["machine_id"],
                    "person_id": sandbox["people"]["ramesh"],
                },
                headers=headers,
            )
        ).json()

    probe = Probe()
    pending: set[asyncio.Future[None]] = set()
    room = rtc.Room()

    def on_text(reader: rtc.TextStreamReader, _identity: str) -> None:
        async def consume() -> None:
            probe.said.put_nowait(json.loads(await reader.read_all()))

        task = asyncio.ensure_future(consume())
        pending.add(task)
        task.add_done_callback(pending.discard)

    room.register_text_stream_handler("paali.state", on_text)
    await room.connect(joined["url"], joined["token"])
    source = rtc.AudioSource(RATE, 1)
    track = rtc.LocalAudioTrack.create_audio_track("mic", source)
    await room.local_participant.publish_track(
        track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
    )
    agent = await _agent_identity(room)

    async def next_said() -> dict[str, object]:
        while True:
            state = await asyncio.wait_for(probe.said.get(), timeout=60)
            if state.get("ready"):
                continue
            if "subtitle" in state:
                print(f"    (en) │ {state['subtitle']}")
                continue
            if "heard" in state:
                print(f"   heard │ {state['heard']}")
                continue
            return state

    first = await next_said()
    print(f"   Paali │ {first['said']}")
    timings: list[float] = []
    for line in LINES:
        pcm = await synthesise(line)
        if args.noise_db is not None:
            pcm = add_noise(pcm, args.noise_db, args.speech_db)
        print(f"  Ramesh │ {line}")
        await room.local_participant.perform_rpc(
            destination_identity=agent, method="start_turn", payload=""
        )
        await speak(source, pcm)
        released = time.perf_counter()
        await room.local_participant.perform_rpc(
            destination_identity=agent, method="end_turn", payload="", response_timeout=20
        )
        state = await next_said()
        timings.append(time.perf_counter() - released)
        print(f"   Paali │ {state['said']}   [{timings[-1] * 1000:.0f} ms to reply text]")
        if state.get("end"):
            break
    await room.disconnect()
    if timings:
        ordered = sorted(timings)
        median_ms, max_ms = ordered[len(ordered) // 2] * 1000, ordered[-1] * 1000
        print(f"\nRelease → reply text: median {median_ms:.0f} ms, max {max_ms:.0f} ms")
    return 0


async def _agent_identity(room: rtc.Room) -> str:
    for _ in range(100):
        for p in room.remote_participants.values():
            if p.kind == rtc.ParticipantKind.PARTICIPANT_KIND_AGENT:
                return p.identity
        await asyncio.sleep(0.1)
    raise RuntimeError("the agent did not join")


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
