"""Shared helpers for Tier 3 voice-simulation tests.

A 'voice scenario' is:
  1. Synthesize one or more caller utterances with OpenAI TTS (Nova voice).
  2. Join a live LiveKit room (the running agent worker auto-dispatches).
  3. Publish caller PCM, then silence so VAD ends the turn.
  4. Capture the agent's response audio, transcribe it with Deepgram.
  5. Optionally repeat for multi-turn scenarios.

All assertions about the DB / dashboard go through the backend HTTP API.
"""

from __future__ import annotations

import asyncio
import os
import struct
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

import httpx
import numpy as np
from livekit import rtc

BACKEND = os.environ.get("EFFIGOV_BACKEND_URL", "http://127.0.0.1:8000")
LIVEKIT_URL = os.environ.get("LIVEKIT_URL", "ws://localhost:7880")
DEEPGRAM_KEY = os.environ["DEEPGRAM_API_KEY"]
OPENAI_KEY = os.environ["OPENAI_API_KEY"]

TTS_VOICE = "nova"          # distinct from the agent's Cartesia voice
TTS_MODEL = "gpt-4o-mini-tts"
CALLER_SR = 24000           # OpenAI TTS PCM output rate
SPEECH_THRESHOLD = 800      # int16 magnitude considered "voiced"


# ---------- TTS / STT helpers --------------------------------------


async def synth_caller(text: str) -> bytes:
    """Synthesize a caller utterance. Returns PCM 24kHz mono s16le bytes."""
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(
            "https://api.openai.com/v1/audio/speech",
            headers={"Authorization": f"Bearer {OPENAI_KEY}", "Content-Type": "application/json"},
            json={"model": TTS_MODEL, "voice": TTS_VOICE, "input": text, "response_format": "pcm"},
        )
        r.raise_for_status()
        return r.content


def wrap_wav(pcm: bytes, sample_rate: int, channels: int = 1) -> bytes:
    """Wrap raw 16-bit PCM in a minimal WAV header for Deepgram."""
    byte_rate = sample_rate * channels * 2
    block_align = channels * 2
    data_size = len(pcm)
    return (
        b"RIFF" + struct.pack("<I", 36 + data_size) + b"WAVE"
        + b"fmt " + struct.pack("<IHHIIHH", 16, 1, channels, sample_rate, byte_rate, block_align, 16)
        + b"data" + struct.pack("<I", data_size) + pcm
    )


async def deepgram_wav(wav: bytes) -> str:
    if not wav:
        return ""
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(
            "https://api.deepgram.com/v1/listen",
            params={"model": "nova-3", "punctuate": "true", "language": "en"},
            headers={"Authorization": f"Token {DEEPGRAM_KEY}", "Content-Type": "audio/wav"},
            content=wav,
        )
        r.raise_for_status()
        data = r.json()
    try:
        return data["results"]["channels"][0]["alternatives"][0]["transcript"]
    except (KeyError, IndexError):
        return ""


# ---------- LiveKit publish/capture --------------------------------


async def _mint_token(room: str, identity: str) -> dict:
    async with httpx.AsyncClient() as c:
        r = await c.post(f"{BACKEND}/token", json={"room": room, "identity": identity}, timeout=5)
        r.raise_for_status()
        return r.json()


async def _publish_pcm(source: rtc.AudioSource, pcm: bytes, sample_rate: int) -> None:
    samples_per_chunk = sample_rate // 100
    bytes_per_chunk = samples_per_chunk * 2
    pos = 0
    while pos < len(pcm):
        chunk = pcm[pos : pos + bytes_per_chunk]
        if len(chunk) < bytes_per_chunk:
            chunk = chunk + b"\x00" * (bytes_per_chunk - len(chunk))
        await source.capture_frame(
            rtc.AudioFrame(data=chunk, sample_rate=sample_rate, num_channels=1, samples_per_channel=samples_per_chunk)
        )
        pos += bytes_per_chunk


async def _publish_silence(source: rtc.AudioSource, sample_rate: int, seconds: float) -> None:
    samples_per_chunk = sample_rate // 100
    bytes_per_chunk = samples_per_chunk * 2
    silence = b"\x00" * bytes_per_chunk
    for _ in range(int(seconds * (sample_rate / samples_per_chunk))):
        await source.capture_frame(
            rtc.AudioFrame(data=silence, sample_rate=sample_rate, num_channels=1, samples_per_channel=samples_per_chunk)
        )


@dataclass
class VoiceTurn:
    caller_said: str
    agent_transcript: str = ""
    response_latency_s: Optional[float] = None
    case_id_at_end: Optional[int] = None


@dataclass
class VoiceSession:
    """A live voice session against the running stack. Use `say()` per caller
    turn; the captured agent reply is transcribed and returned."""

    room_name: str = ""
    identity: str = "caller-sim"
    _room: rtc.Room = field(default=None)  # type: ignore[assignment]
    _source: rtc.AudioSource = field(default=None)  # type: ignore[assignment]
    _agent_frames: list = field(default_factory=list)  # (ts, voiced, pcm)
    _agent_sample_rate: int = 0
    _agent_channels: int = 1
    _last_voice_ts: float = 0.0

    async def connect(self) -> None:
        if not self.room_name:
            self.room_name = f"voice-sim-{int(time.time())}"
        token = await _mint_token(self.room_name, self.identity)
        self._room = rtc.Room()

        @self._room.on("track_subscribed")
        def _on_track(track: rtc.Track, _publication, participant: rtc.RemoteParticipant):
            if track.kind != rtc.TrackKind.KIND_AUDIO:
                return
            if "caller" in (participant.identity or "").lower():
                return
            stream = rtc.AudioStream(track)

            async def _reader():
                async for ev in stream:
                    frame = ev.frame
                    pcm = bytes(frame.data)
                    self._agent_sample_rate = self._agent_sample_rate or frame.sample_rate
                    self._agent_channels = self._agent_channels or frame.num_channels
                    arr = np.frombuffer(pcm, dtype=np.int16)
                    voiced = arr.size > 0 and int(np.abs(arr).max()) > SPEECH_THRESHOLD
                    now = time.time()
                    if voiced:
                        self._last_voice_ts = now
                    self._agent_frames.append((now, voiced, pcm))

            asyncio.create_task(_reader())

        await self._room.connect(token["url"], token["token"], options=rtc.RoomOptions(auto_subscribe=True))
        self._source = rtc.AudioSource(CALLER_SR, 1)
        track = rtc.LocalAudioTrack.create_audio_track("caller-mic", self._source)
        await self._room.local_participant.publish_track(
            track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
        )

    async def wait_for_greeting(self, seconds: float = 6.0) -> None:
        """Silence-feed for `seconds` so the agent's greeting plays out before
        the caller starts talking."""
        await _publish_silence(self._source, CALLER_SR, seconds)

    async def say(self, text: str, max_wait_for_reply: float = 25.0) -> VoiceTurn:
        """Speak `text` as the caller, then capture & transcribe the agent's
        reply. Returns a VoiceTurn with the agent transcript and latency."""
        pcm = await synth_caller(text)
        await _publish_pcm(self._source, pcm, CALLER_SR)
        # Trailing silence ends the user turn.
        await _publish_silence(self._source, CALLER_SR, 1.2)
        speak_end = time.time()

        # Wait for response: 1.5s of silence on the agent track signals turn end.
        deadline = time.time() + max_wait_for_reply
        while time.time() < deadline:
            await _publish_silence(self._source, CALLER_SR, 0.2)
            if self._last_voice_ts > speak_end and (time.time() - self._last_voice_ts) > 1.5:
                break
        await _publish_silence(self._source, CALLER_SR, 0.4)

        # Slice the reply: everything received after the caller finished.
        reply_pcm = b"".join(p for ts, _v, p in self._agent_frames if ts >= speak_end - 0.2)
        first_voice = next((ts for ts, v, _ in self._agent_frames if v and ts > speak_end), None)
        latency = (first_voice - speak_end) if first_voice else None

        sr, ch = self._agent_sample_rate or 48000, self._agent_channels or 1
        transcript = await deepgram_wav(wrap_wav(reply_pcm, sr, ch)) if reply_pcm else ""

        # Reset per-turn voiced timestamp so the next say() can detect the next
        # response boundary.
        self._last_voice_ts = 0.0

        return VoiceTurn(caller_said=text, agent_transcript=transcript, response_latency_s=latency)

    async def disconnect(self) -> None:
        if self._room:
            try:
                await self._room.disconnect()
            except Exception:
                pass


# ---------- backend helpers (test-only) ----------------------------


async def list_cases(q: Optional[str] = None) -> list:
    async with httpx.AsyncClient(timeout=10) as c:
        params = {"q": q} if q else {}
        r = await c.get(f"{BACKEND}/cases", params=params)
        r.raise_for_status()
        return r.json()


async def get_case(case_id: int) -> dict:
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.get(f"{BACKEND}/cases/{case_id}")
        r.raise_for_status()
        return r.json()


async def create_seed_case(**fields) -> dict:
    payload = {"caller_location": "San Francisco", **fields}
    async with httpx.AsyncClient(timeout=10) as c:
        r = await c.post(f"{BACKEND}/cases", json=payload)
        r.raise_for_status()
        return r.json()
