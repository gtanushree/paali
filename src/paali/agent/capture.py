"""Keeping each push-to-talk turn's audio, so every note points at the recording it came from.

The button gives exact turn boundaries, so a second stream on the speaker's microphone track
buffers frames between press and release. The audio kept is what Paali heard: in the try-it
page that includes any factory noise the visitor mixed in.
"""

import asyncio
import io
import wave
from collections.abc import AsyncIterator

from livekit import rtc

from paali.log.audio import AudioStore

RATE = 16000
# A turn longer than this is cut: a handover is not a speech.
MAX_SECONDS = 45


class TurnRecorder:
    def __init__(self, audio: AudioStore) -> None:
        self._audio = audio
        self._frames: list[bytes] = []
        self._recording = False
        self._task: asyncio.Task[None] | None = None

    def attach(self, participant: rtc.RemoteParticipant) -> None:
        stream = rtc.AudioStream.from_participant(
            participant=participant,
            track_source=rtc.TrackSource.SOURCE_MICROPHONE,
            sample_rate=RATE,
            num_channels=1,
        )
        self._task = asyncio.create_task(self._pump(stream))

    async def _pump(self, stream: rtc.AudioStream) -> None:
        limit = RATE * 2 * MAX_SECONDS
        async for event in stream:
            if self._recording and sum(len(f) for f in self._frames) < limit:
                self._frames.append(bytes(event.frame.data))

    def start(self) -> None:
        self._frames, self._recording = [], True

    def stop(self) -> str | None:
        """Stop recording and store the turn; its audio hash, or None if nothing was heard."""
        self._recording = False
        if not self._frames:
            return None
        return self._audio.put(to_wav(b"".join(self._frames)))

    async def close(self) -> None:
        if self._task:
            self._task.cancel()


def to_wav(pcm: bytes, rate: int = RATE) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm)
    return buffer.getvalue()


async def wav_frames(data: bytes, chunk_ms: int = 20) -> AsyncIterator[rtc.AudioFrame]:
    """A stored recording as audio frames, to play it back into the session."""
    with wave.open(io.BytesIO(data), "rb") as wav:
        rate, channels = wav.getframerate(), wav.getnchannels()
        per_chunk = rate * chunk_ms // 1000
        while chunk := wav.readframes(per_chunk):
            yield rtc.AudioFrame(
                data=chunk,
                sample_rate=rate,
                num_channels=channels,
                samples_per_channel=len(chunk) // (2 * channels),
            )
