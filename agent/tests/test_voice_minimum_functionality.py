"""Tier 3 — Voice-driven coverage of every bullet in the take-home prompt.

Each test:
  - synthesizes natural caller speech
  - publishes into a live LiveKit room with the running Effie agent worker
  - captures the agent's audio reply, transcribes it with Deepgram
  - asserts the resulting DB state (i.e. the actual case row)

These tests require the local stack to be running:
  livekit-server --dev  +  backend  +  agent worker
"""

from __future__ import annotations

import time
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))

from _voice_harness import (  # noqa: E402
    BACKEND,
    VoiceSession,
    create_seed_case,
    get_case,
    list_cases,
)


# Long timeout because real STT→LLM→TTS round-trips take a while.
pytestmark = pytest.mark.asyncio


@pytest_asyncio.fixture
async def session():
    s = VoiceSession()
    await s.connect()
    yield s
    await s.disconnect()


# ----------------------------------------------------------------------
# Prompt: "the agent should be able to: Greet the user"
# Prompt: "the agent should ... Collect a few pieces of structured information"
# Prompt: "Perform at least one backend action through a tool or API call"
# Prompt: "Respond based on the result"
# Prompt: "Example actions: Create a case"
# ----------------------------------------------------------------------


async def test_voice_creates_case_with_full_intake(session: VoiceSession):
    """Caller reports a new issue. Agent must: (a) actually be there (greeted),
    (b) parse name+phone+issue+address, (c) hit the backend, (d) acknowledge."""
    existing = {c["id"] for c in await list_cases()}

    await session.wait_for_greeting(6.0)
    turn = await session.say(
        "Hi, this is Priya Singh. My phone is 415-555-8821. "
        "I'd like to report a damaged sidewalk in front of 1500 Mission Street."
    )

    assert turn.agent_transcript, "agent never spoke"
    assert turn.response_latency_s is not None and turn.response_latency_s < 8.0, (
        f"latency too high: {turn.response_latency_s}"
    )

    # Settle: agent hits backend after the TTS finishes streaming.
    for _ in range(20):
        cases = await list_cases()
        new = [c for c in cases if c["id"] not in existing]
        if new:
            break
        time.sleep(0.5)
    assert new, "no new case appeared after voice intake"
    c = new[0]
    assert "priya" in (c.get("caller_name") or "").lower()
    assert "8821" in (c.get("phone") or "")
    assert "sidewalk" in ((c.get("issue_type") or "") + " " + (c.get("description") or "")).lower()
    assert c["status"] == "new"


# ----------------------------------------------------------------------
# Prompt: "Example actions: Look up an existing case by phone number or case ID"
# Prompt: "Example actions: Update a case status or note"
#
# This is the EXACT bug the user reported: "agent can look up but tells me it
# can't update". The fix bound state.case_id on a successful lookup; this test
# proves the agent can now update a looked-up case.
# ----------------------------------------------------------------------


async def test_voice_lookup_then_update_status(session: VoiceSession):
    """Caller calls in about an existing case. Agent looks it up by phone, then
    updates its status to 'resolved' on the same call."""
    seed = await create_seed_case(
        caller_name="Jordan Wells",
        phone="(415) 555-7421",
        issue_type="missed trash pickup",
        address="980 Howard Street",
        department="Public Works",
    )
    seed_id = seed["id"]
    assert seed["status"] == "new"

    await session.wait_for_greeting(6.0)

    # Turn 1: look up
    t1 = await session.say(
        "Hi, I'm calling about my existing case. My phone number is 415-555-7421."
    )
    assert t1.agent_transcript, "agent did not respond to lookup"

    # Turn 2: ask for status update on the same case
    t2 = await session.say(
        "Thanks. Can you go ahead and mark that case as resolved? The city already fixed it."
    )
    assert t2.agent_transcript, "agent did not respond to update request"

    # Settle and verify the seed case is now resolved (NOT a new case spawned).
    final = None
    for _ in range(20):
        c = await get_case(seed_id)
        if c["status"] == "resolved":
            final = c
            break
        time.sleep(0.5)
    assert final is not None, (
        f"seed case #{seed_id} was NOT moved to resolved. Agent transcript was: "
        f"t1={t1.agent_transcript!r} t2={t2.agent_transcript!r}"
    )

    # And the agent's reply should not be the "I can't update" refusal.
    combined = (t1.agent_transcript + " " + t2.agent_transcript).lower()
    assert "can't update" not in combined and "cannot update" not in combined, (
        f"agent incorrectly refused to update a looked-up case: {t2.agent_transcript!r}"
    )

    # The audit log should now have a status_changed event.
    events = final.get("events", [])
    if not events:  # detail endpoint may have been refetched
        c = await get_case(seed_id)
        events = c.get("events", [])
    assert any(
        e["kind"] == "status_changed" and e["new_value"] == "resolved" for e in events
    ), f"no status_changed audit event found: {events}"


# ----------------------------------------------------------------------
# Stretch prompt: "The status can change multiple times as the interaction
#                  progresses."
# ----------------------------------------------------------------------


async def test_voice_status_changes_multiple_times(session: VoiceSession):
    """During a single call the agent moves a case through new → in_progress → resolved."""
    seed = await create_seed_case(
        caller_name="Marcus Hill",
        phone="(415) 555-3082",
        issue_type="streetlight out",
        address="22nd & Folsom",
        department="Public Works",
    )
    seed_id = seed["id"]

    await session.wait_for_greeting(6.0)

    await session.say("Hi, I'm calling about my case. My number is 415-555-3082.")
    await session.say("Could you move it to in-progress? A crew was just dispatched.")
    await session.say("Thanks. They've finished. Mark it as resolved please.")

    # Wait for the second status transition to land.
    for _ in range(25):
        c = await get_case(seed_id)
        statuses_seen = [e["new_value"] for e in c.get("events", []) if e["kind"] == "status_changed"]
        if "in_progress" in statuses_seen and "resolved" in statuses_seen:
            break
        time.sleep(0.5)

    c = await get_case(seed_id)
    transitions = [e["new_value"] for e in c.get("events", []) if e["kind"] == "status_changed"]
    assert "in_progress" in transitions, f"missed in_progress transition: {transitions}"
    assert "resolved" in transitions, f"missed resolved transition: {transitions}"


# ----------------------------------------------------------------------
# Stretch prompt: "The case appears in the dashboard as soon as the call starts."
# Stretch prompt: "The transcript streams in dynamically as the conversation
#                  progresses."
#
# Verify by opening a WS subscription before the call and asserting we see
# case.created and transcript.appended events arrive in real time (not just at
# end-of-call).
# ----------------------------------------------------------------------


async def test_voice_streams_transcript_to_dashboard_via_ws(session: VoiceSession):
    """Open a WS subscription, run a voice call, assert we see live events."""
    import json
    import asyncio
    import websockets

    received: list[dict] = []

    async def collector(ws):
        try:
            while True:
                msg = await ws.recv()
                received.append(json.loads(msg))
        except Exception:
            pass

    ws = await websockets.connect("ws://127.0.0.1:8000/ws", max_size=None)
    collector_task = asyncio.create_task(collector(ws))
    # Give the collector a moment to receive the hello frame before we start
    # the voice call — guarantees the subscription is fully established.
    for _ in range(20):
        if any(e.get("type") == "hello" for e in received):
            break
        await asyncio.sleep(0.1)

    try:
        await session.wait_for_greeting(6.0)
        await session.say(
            "Hi, my name is Ramon Ortiz, phone 415-555-9911, "
            "I want to report a noise complaint at 18th and Valencia."
        )
        # Actively poll until we see both required events, up to 10s.
        for _ in range(50):
            types = [e.get("type") for e in received]
            if "case.created" in types and "transcript.appended" in types:
                break
            await asyncio.sleep(0.2)
    finally:
        collector_task.cancel()
        try:
            await ws.close()
        except Exception:
            pass

    types = [e.get("type") for e in received]
    assert "case.created" in types, f"no live case.created event seen: {types}"
    assert types.count("transcript.appended") >= 1, (
        f"expected at least one live transcript.appended event, got: {types}"
    )


# ----------------------------------------------------------------------
# LIVE indicator: while a call is in progress, /live_calls must include the
# case_id and the case's is_live field must be true. After the agent's
# session closes, both must clear.
# ----------------------------------------------------------------------


async def test_live_indicator_turns_on_during_call_and_off_after(session: VoiceSession):
    import asyncio
    existing = {c["id"] for c in await list_cases()}

    await session.wait_for_greeting(6.0)
    await session.say(
        "Hi, my name is Talia Greene, phone 415-555-2255, "
        "I want to report a sidewalk crack at 18th and Mission."
    )

    # The agent should have called create_case → /call_started. Poll briefly.
    live_ids: list[int] = []
    for _ in range(20):
        async with httpx.AsyncClient(timeout=5) as c:
            live_ids = (await c.get(f"{BACKEND}/live_calls")).json()
        if live_ids:
            break
        await asyncio.sleep(0.5)
    assert live_ids, "no case marked live during voice call"

    # The new case appears in the listing AND has is_live=True.
    cases = await list_cases()
    new = [c for c in cases if c["id"] not in existing]
    assert new, "new case did not appear in /cases"
    assert any(c["is_live"] for c in new), f"new case not flagged live: {new}"

    # Tear down: explicitly disconnect, then wait for /call_ended to fire.
    await session.disconnect()

    for _ in range(40):
        async with httpx.AsyncClient(timeout=5) as c:
            live_ids = (await c.get(f"{BACKEND}/live_calls")).json()
        if not live_ids:
            break
        await asyncio.sleep(0.5)
    assert live_ids == [], f"live indicator did not clear after call: {live_ids}"
