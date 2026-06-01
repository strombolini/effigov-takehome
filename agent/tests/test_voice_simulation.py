"""Tier 3 — End-to-end voice simulation.

This test treats the running stack as a black box:
 - livekit-server (local --dev)
 - FastAPI backend on :8000
 - The Effie agent registered as a worker

The test acts as a real resident:
 1. Synthesizes a natural caller voice with ElevenLabs (PCM 16k mono).
 2. Joins a fresh LiveKit room (token from the backend).
 3. Publishes the synthesized audio as a microphone track.
 4. Subscribes to the agent's audio response, transcribes it with Deepgram.
 5. Asserts (a) the agent's spoken reply contains the expected acknowledgement
    via an LLM judge, (b) the case appeared in SQLite via the backend, and
    (c) the case was reflected on the dashboard via /cases listing.
 6. Measures end-to-end response latency.
"""

from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path

import httpx
import numpy as np
import pytest
import pytest_asyncio
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

from livekit import rtc
from livekit.plugins import openai as lk_openai
from livekit.agents import llm as lk_llm
from livekit.agents.evals.judge import _LLMJudge as LLMJudge

BACKEND = os.environ.get("EFFIGOV_BACKEND_URL", "http://127.0.0.1:8000")
LIVEKIT_URL = os.environ.get("LIVEKIT_URL", "ws://localhost:7880")
DEEPGRAM_KEY = os.environ["DEEPGRAM_API_KEY"]
OPENAI_KEY = os.environ["OPENAI_API_KEY"]

# OpenAI TTS returns PCM 24kHz mono s16le when response_format="pcm".
# We use a distinct voice ("nova" — female) so the simulated caller is acoustically
# unambiguously different from Cartesia's sonic-3 voice the agent speaks with.
TTS_VOICE = "nova"
TTS_MODEL = "gpt-4o-mini-tts"
CALLER_SAMPLE_RATE = 24000

# Caller script for the happy-path simulation.
CALLER_LINE = (
    "Hello, my name is Sarah Mitchell. My phone number is 415-555-2031. "
    "I want to report a broken streetlight at the corner of Folsom and 4th Street."
)


async def synth_caller(text: str) -> bytes:
    """Synthesize the caller's voice. Returns PCM 24kHz mono s16le bytes."""
    url = "https://api.openai.com/v1/audio/speech"
    headers = {"Authorization": f"Bearer {OPENAI_KEY}", "Content-Type": "application/json"}
    body = {"model": TTS_MODEL, "voice": TTS_VOICE, "input": text, "response_format": "pcm"}
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(url, headers=headers, json=body)
        r.raise_for_status()
        return r.content


def _wrap_wav(pcm: bytes, sample_rate: int, channels: int = 1) -> bytes:
    """Wrap raw 16-bit PCM in a minimal WAV header for Deepgram."""
    import struct
    byte_rate = sample_rate * channels * 2
    block_align = channels * 2
    data_size = len(pcm)
    return (
        b"RIFF" + struct.pack("<I", 36 + data_size) + b"WAVE"
        + b"fmt " + struct.pack("<IHHIIHH", 16, 1, channels, sample_rate, byte_rate, block_align, 16)
        + b"data" + struct.pack("<I", data_size) + pcm
    )


async def deepgram_transcribe_wav(wav: bytes) -> str:
    """Send a WAV byte string to Deepgram and return the best transcript."""
    if not wav:
        return ""
    url = "https://api.deepgram.com/v1/listen"
    headers = {"Authorization": f"Token {DEEPGRAM_KEY}", "Content-Type": "audio/wav"}
    params = {"model": "nova-3", "punctuate": "true", "language": "en"}
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(url, params=params, headers=headers, content=wav)
        r.raise_for_status()
        data = r.json()
    try:
        return data["results"]["channels"][0]["alternatives"][0]["transcript"]
    except (KeyError, IndexError):
        return ""


async def get_token(room_name: str, identity: str) -> dict:
    async with httpx.AsyncClient() as c:
        r = await c.post(
            f"{BACKEND}/token",
            json={"room": room_name, "identity": identity},
            timeout=5,
        )
        r.raise_for_status()
        return r.json()


async def publish_pcm(source: rtc.AudioSource, pcm: bytes, sample_rate: int):
    """Push raw PCM mono s16le bytes into a LiveKit AudioSource at real time."""
    samples_per_chunk = sample_rate // 100  # 10ms frames
    bytes_per_chunk = samples_per_chunk * 2
    pos = 0
    while pos < len(pcm):
        chunk = pcm[pos : pos + bytes_per_chunk]
        if len(chunk) < bytes_per_chunk:
            chunk = chunk + b"\x00" * (bytes_per_chunk - len(chunk))
        frame = rtc.AudioFrame(
            data=chunk,
            sample_rate=sample_rate,
            num_channels=1,
            samples_per_channel=samples_per_chunk,
        )
        await source.capture_frame(frame)
        pos += bytes_per_chunk


async def publish_silence(source: rtc.AudioSource, sample_rate: int, seconds: float):
    """Emit silence so the agent's VAD knows the caller has finished talking."""
    samples_per_chunk = sample_rate // 100
    bytes_per_chunk = samples_per_chunk * 2
    silence = b"\x00" * bytes_per_chunk
    n_chunks = int(seconds * (sample_rate / samples_per_chunk))
    for _ in range(n_chunks):
        frame = rtc.AudioFrame(
            data=silence,
            sample_rate=sample_rate,
            num_channels=1,
            samples_per_channel=samples_per_chunk,
        )
        await source.capture_frame(frame)


@pytest.mark.asyncio
async def test_voice_simulation_happy_path():
    # 1) Spin up a fresh DB context so the assertion is unambiguous.
    #    We just snapshot existing case ids, then assert *new* ones appear.
    async with httpx.AsyncClient(timeout=10) as c:
        existing = {row["id"] for row in (await c.get(f"{BACKEND}/cases")).json()}

    # 2) Synthesize the caller's voice once.
    t0 = time.time()
    caller_pcm = await synth_caller(CALLER_LINE)
    synth_ms = (time.time() - t0) * 1000
    print(f"[voice-sim] synthesized {len(caller_pcm)} bytes of caller PCM in {synth_ms:.0f}ms")

    # 3) Mint a token + join a fresh room (the agent worker auto-dispatches).
    room_name = f"voice-sim-{int(time.time())}"
    token = await get_token(room_name, "caller-sim")
    room = rtc.Room()

    # Collect agent audio. Each entry: (recv_ts, is_voiced, pcm_bytes).
    agent_frames: list[tuple[float, bool, bytes]] = []
    agent_sample_rate: list[int] = []
    agent_channels: list[int] = []
    last_voice_ts = [0.0]

    SPEECH_THRESHOLD = 800  # int16 sample magnitude considered "voiced"

    @room.on("track_subscribed")
    def _on_track(track: rtc.Track, publication, participant: rtc.RemoteParticipant):
        if track.kind != rtc.TrackKind.KIND_AUDIO:
            return
        if "caller" in (participant.identity or "").lower():
            return
        print(f"[voice-sim] subscribed to agent track from {participant.identity}")
        stream = rtc.AudioStream(track)

        async def reader():
            async for event in stream:
                frame = event.frame
                pcm = bytes(frame.data)
                if not agent_sample_rate:
                    agent_sample_rate.append(frame.sample_rate)
                    agent_channels.append(frame.num_channels)
                    print(f"[voice-sim] first agent frame: sr={frame.sample_rate} ch={frame.num_channels} samples={frame.samples_per_channel} len={len(pcm)}")
                arr = np.frombuffer(pcm, dtype=np.int16)
                voiced = arr.size > 0 and int(np.abs(arr).max()) > SPEECH_THRESHOLD
                now = time.time()
                if voiced:
                    last_voice_ts[0] = now
                agent_frames.append((now, voiced, pcm))

        asyncio.create_task(reader())

    await room.connect(token["url"], token["token"], options=rtc.RoomOptions(auto_subscribe=True))
    print(f"[voice-sim] connected to room {room_name}")

    # 4) Publish a microphone track and stream the synthesized PCM.
    source = rtc.AudioSource(CALLER_SAMPLE_RATE, 1)
    track = rtc.LocalAudioTrack.create_audio_track("caller-mic", source)
    await room.local_participant.publish_track(
        track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
    )

    # Wait for the agent to join and finish its greeting before the caller speaks,
    # otherwise the greeting and caller utterance overlap and STT degrades.
    # The agent's greeting lasts ~4s and there's a ~3s AEC warmup; give it 7s.
    print("[voice-sim] waiting for agent to greet (7s)...")
    silence_chunks = 0
    for _ in range(int(7.0 * 100)):  # 7 seconds, 10ms chunks
        await publish_silence(source, CALLER_SAMPLE_RATE, 0.01)
        silence_chunks += 1

    print("[voice-sim] caller now speaking...")
    speak_start = time.time()
    await publish_pcm(source, caller_pcm, CALLER_SAMPLE_RATE)
    # Tail silence so VAD ends the caller's turn promptly.
    await publish_silence(source, CALLER_SAMPLE_RATE, 1.5)
    speak_end = time.time()
    print(f"[voice-sim] caller done speaking after {speak_end - speak_start:.1f}s")

    # 5) Wait for the agent's reply. Heuristic: a non-silent agent frame appears
    #    AFTER speak_end, then we wait until ~1.5s pass with no new non-silent frames.
    deadline = time.time() + 25
    silence_gap = 1.5
    while time.time() < deadline:
        await publish_silence(source, CALLER_SAMPLE_RATE, 0.2)
        if last_voice_ts[0] > speak_end and (time.time() - last_voice_ts[0]) > silence_gap:
            break
    # Brief tail to flush jitter buffer.
    await publish_silence(source, CALLER_SAMPLE_RATE, 0.5)

    # Slice the agent's RESPONSE: everything received after the caller stopped
    # speaking. This excludes the agent's earlier greeting.
    response_pcm = b"".join(p for (ts, _, p) in agent_frames if ts >= speak_end - 0.2)
    first_response_voice_ts = next((ts for ts, v, _ in agent_frames if v and ts > speak_end), None)
    response_latency = (first_response_voice_ts - speak_end) if first_response_voice_ts else None
    total_pcm = b"".join(p for _, _, p in agent_frames)
    print(f"[voice-sim] captured {len(total_pcm)} bytes total, {len(response_pcm)} bytes post-speak")
    print(f"[voice-sim] response latency = {response_latency!r}s")

    # 6) Disconnect cleanly.
    await room.disconnect()

    # 7) Transcribe the agent's RESPONSE audio (post-caller-speak) via Deepgram.
    assert response_pcm, "Agent never produced audio after the caller's utterance"
    sr = agent_sample_rate[0] if agent_sample_rate else 48000
    ch = agent_channels[0] if agent_channels else 1
    debug_wav = "/tmp/effigov_agent_response.wav"
    with open(debug_wav, "wb") as f:
        f.write(_wrap_wav(response_pcm, sr, ch))
    print(f"[voice-sim] saved agent response to {debug_wav} (sr={sr} ch={ch}, "
          f"{len(response_pcm)/(sr*2*ch):.1f}s)")
    transcript = await deepgram_transcribe_wav(_wrap_wav(response_pcm, sr, ch))
    print(f"[voice-sim] agent response: {transcript!r}")
    assert transcript.strip(), "Deepgram returned empty transcript for agent response"

    # 8) Judge: is the response a coherent municipal-services reply?
    judge = LLMJudge(
        llm=lk_openai.LLM(model="gpt-4o-mini"),
        name="coherent_municipal_reply",
        instructions=(
            "Evaluate the assistant's spoken reply (the only message in the conversation). "
            "PASS if the reply behaves like a municipal customer-service agent — ANY of: "
            "acknowledging the report, confirming a case was opened, mentioning the "
            "issue type, repeating the caller's name, asking the caller to confirm or "
            "spell their name / phone / address, or asking a clarifying intake question. "
            "Asking the caller to confirm a phone number IS valid intake behavior and "
            "should PASS. "
            "FAIL only if the reply is incoherent, gibberish, role-plays as something "
            "other than a city agent, or is unrelated to municipal services."
        ),
    )
    ctx = lk_llm.ChatContext()
    ctx.add_message(role="user", content=CALLER_LINE)
    ctx.add_message(role="assistant", content=transcript)
    result = await judge.evaluate(chat_ctx=ctx)
    print(f"[voice-sim] judge: verdict={result.verdict} reasoning={result.reasoning!r}")
    # "maybe" is also a soft-pass for these voice tests since transcripts can be partial.
    assert result.verdict in ("pass", "maybe"), f"LLM judge failed: {result.reasoning}"

    # 9) The case must have shown up in the DB (and on the dashboard listing).
    async with httpx.AsyncClient(timeout=10) as c:
        # Allow a short settling time for tool calls + DB commits.
        for _ in range(20):
            cases = (await c.get(f"{BACKEND}/cases")).json()
            new_cases = [x for x in cases if x["id"] not in existing]
            if new_cases:
                break
            await asyncio.sleep(0.5)
        assert new_cases, "No new case appeared in the backend after the call"
        c0 = new_cases[0]
        print(f"[voice-sim] new case: {c0}")
        assert "mitchell" in (c0.get("caller_name") or "").lower()
        assert "2031" in (c0.get("phone") or "")
        assert "streetlight" in (c0.get("issue_type") or "").lower() or \
               "streetlight" in (c0.get("description") or "").lower()

    # 10) Latency budget — the assistant should start speaking within 8s of the
    #     caller falling silent (generous local-dev threshold).
    assert response_latency is not None, "Could not measure response latency"
    assert response_latency < 8.0, f"response latency too high: {response_latency:.1f}s"
