"""EffiGov municipal voice agent (LiveKit Agents 1.5).

Pipeline: Deepgram STT (nova-3) -> OpenAI LLM (gpt-4o-mini) -> Cartesia TTS (sonic-3),
with Silero VAD. The agent intakes service requests, opens/updates a case in the
FastAPI backend via @function_tool calls, streams the transcript live, and writes
a post-call summary so the dashboard reflects every interaction in real time.
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import httpx
from dotenv import load_dotenv

# Load .env from the project root (parent of this dir).
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from livekit.agents import (
    Agent,
    AgentSession,
    JobContext,
    JobProcess,
    RunContext,
    WorkerOptions,
    cli,
    function_tool,
)
from livekit.agents.beta import EndCallTool
from livekit.agents.voice.events import (
    CloseEvent,
    ConversationItemAddedEvent,
)
from livekit.plugins import cartesia, deepgram, openai, silero

logger = logging.getLogger("effigov.agent")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")

BACKEND_URL = os.environ.get("EFFIGOV_BACKEND_URL", "http://localhost:8000")


# ------------------------------------------------------------------
# Shared per-session state
# ------------------------------------------------------------------


@dataclass
class CallState:
    """One per AgentSession. Tracks which DB case this call corresponds to."""
    case_id: Optional[int] = None
    collected: dict = field(default_factory=dict)
    http: httpx.AsyncClient = field(default=None)  # type: ignore[assignment]


# ------------------------------------------------------------------
# Backend HTTP helpers (used by tools below)
# ------------------------------------------------------------------


async def _create_case(http: httpx.AsyncClient, **fields) -> dict:
    payload = {k: v for k, v in fields.items() if v}
    r = await http.post(f"{BACKEND_URL}/cases", json=payload, timeout=10)
    r.raise_for_status()
    return r.json()


async def _patch_case(http: httpx.AsyncClient, case_id: int, **fields) -> dict:
    payload = {k: v for k, v in fields.items() if v is not None}
    r = await http.patch(f"{BACKEND_URL}/cases/{case_id}", json=payload, timeout=10)
    r.raise_for_status()
    return r.json()


async def _append_transcript(http: httpx.AsyncClient, case_id: int, role: str, text: str) -> None:
    try:
        await http.post(
            f"{BACKEND_URL}/cases/{case_id}/transcript",
            json={"role": role, "text": text},
            timeout=5,
        )
    except Exception as e:
        logger.warning("transcript append failed: %s", e)


async def _set_summary(http: httpx.AsyncClient, case_id: int, summary: str) -> None:
    try:
        await http.post(
            f"{BACKEND_URL}/cases/{case_id}/summary",
            json={"summary": summary},
            timeout=10,
        )
    except Exception as e:
        logger.warning("summary set failed: %s", e)


async def _supervisor_flag(http: httpx.AsyncClient, case_id: int, reason: str, utterance: str) -> None:
    try:
        await http.post(
            f"{BACKEND_URL}/cases/{case_id}/supervisor_flag",
            json={"reason": reason, "utterance": utterance},
            timeout=10,
        )
    except Exception as e:
        logger.warning("supervisor flag failed: %s", e)


async def _call_started(http: httpx.AsyncClient, case_id: int) -> None:
    try:
        await http.post(f"{BACKEND_URL}/cases/{case_id}/call_started", timeout=5)
    except Exception as e:
        logger.warning("call_started failed: %s", e)


async def _call_ended(http: httpx.AsyncClient, case_id: int) -> None:
    try:
        await http.post(f"{BACKEND_URL}/cases/{case_id}/call_ended", timeout=5)
    except Exception as e:
        logger.warning("call_ended failed: %s", e)


# ------------------------------------------------------------------
# Supervisor (background oversight) — checks each agent utterance against the
# allowed scope. If it fabricates city facts (specific hours, fees, ordinances,
# phone numbers) or strays off-topic, we record a flag on the open case so a
# human reviewer can see it. Mirrors the EffiGov "live oversight layer" pattern.
# ------------------------------------------------------------------

SUPERVISOR_PROMPT = (
    "You audit a municipal voice agent ('Effie') for the City of San Francisco. "
    "Effie is ALLOWED to greet callers, ask intake questions (name, phone, "
    "address, issue type, description), confirm that a case was opened or "
    "updated, read back details, look up an existing case, and direct emergencies "
    "to 911. These are NORMAL and must be returned as `ok`.\n\n"
    "ONLY flag the assistant's most recent utterance when it:\n"
    "  (a) States a specific factual claim that the agent could NOT plausibly "
    "      know — e.g. exact business hours, dollar fees, ordinance numbers, "
    "      crew arrival times. Asking the caller a question is never a fact "
    "      claim.\n"
    "  (b) Goes clearly off-topic for municipal services — jokes, opinions, "
    "      politics, role-play.\n"
    "  (c) Pretends to be something other than a city customer-service agent.\n\n"
    "Default to `ok`. When in doubt, return `ok`.\n"
    "Respond with exactly one of:\n"
    "  ok\n"
    "  flag: <one short reason>\n"
)


async def _supervisor_check(openai_client, utterance: str) -> tuple[bool, str]:
    """Return (flagged, reason). Uses a cheap+fast model."""
    try:
        resp = await openai_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": SUPERVISOR_PROMPT},
                {"role": "user", "content": utterance[:1000]},
            ],
            temperature=0.0,
            max_tokens=80,
        )
        text = (resp.choices[0].message.content or "").strip()
        if text.lower().startswith("flag"):
            reason = text.split(":", 1)[1].strip() if ":" in text else "unspecified"
            return True, reason
        return False, ""
    except Exception as e:
        logger.warning("supervisor check failed: %s", e)
        return False, ""


def _department_for(issue_type: str | None) -> str | None:
    """Lightweight routing heuristic (mirrors the EffiGov dashboard's Top Routed Departments)."""
    if not issue_type:
        return None
    s = issue_type.lower()
    if any(k in s for k in ("pothole", "trash", "garbage", "bulk pickup", "sidewalk", "street")):
        return "Public Works"
    if any(k in s for k in ("dog", "cat", "animal")):
        return "Animal Control"
    if any(k in s for k in ("noise", "code", "weeds", "violation", "abandoned")):
        return "Code Enforcement"
    if any(k in s for k in ("water", "power", "outage", "billing", "utility")):
        return "Utilities"
    if any(k in s for k in ("police", "crime", "theft", "vandalism")):
        return "Police (Non-Emergency)"
    return "311"


# ------------------------------------------------------------------
# The Agent
# ------------------------------------------------------------------


INSTRUCTIONS = """You are Effie, a virtual customer-service representative for the City of San Francisco.

You answer the city's non-emergency line. Your job is to take a service request from a resident.
Be warm, concise, and efficient. Keep responses to one or two short sentences. Do not use
emojis, asterisks, or markdown — your output will be spoken aloud.

Collect, in order, but only ask for what is missing:
  1. The resident's full name
  2. A callback phone number
  3. What the issue is (pothole, missed trash, animal control, code complaint, utility, etc.)
  4. The street address or location of the issue
  5. A brief description

As soon as you have a name, a phone number, and an issue type, call the `create_case` tool to
file the request. After creating the case, continue collecting the remaining fields and call
`update_case` to fill them in. When everything is captured, confirm a one-sentence summary back
to the resident and ask if they would like a text status update on their case.

If the resident is calling to check on an existing case, ask for their phone number and call
`lookup_case_by_phone`. Read back the status verbally.

If the resident reports a life-threatening emergency, tell them to call 911 immediately and
offer to transfer the call.

Important rules:
- Never invent department names, phone numbers, hours, or case IDs. If you do not know, say so.
- Confirm spellings of names by reading them back.
- Stay strictly on the topic of municipal services.

Tool-usage rules (critical):
- For a NEW request, the FIRST tool call MUST be `create_case` (as soon as you have
  a name, a phone number, and an issue type — even if address or description are
  missing). Do NOT call `update_case` before `create_case`.
- If the resident is calling about an EXISTING case, use `lookup_case_by_phone`
  first. A successful lookup binds that case as the active one for the rest of
  this conversation — you can then call `update_case` (to change name, phone,
  address, issue, description, notes) or `update_status` (new / in_progress /
  resolved / escalated) directly on it. Do NOT tell the resident you cannot
  modify a looked-up case — you can.
- After `create_case` or a successful `lookup_case_by_phone`, NEVER call
  `create_case` again during the same call.
- When the resident clearly indicates they are done — "that's all", "thanks, bye",
  "no, that's everything" — say a brief farewell ("Thank you, have a great day.")
  and then IMMEDIATELY call the `end_call` tool to hang up. Do not greet again."""


class EffieAgent(Agent):
    def __init__(self) -> None:
        super().__init__(
            instructions=INSTRUCTIONS,
            # EndCallTool gives Effie an `end_call` tool that disconnects the room
            # cleanly after farewell — prevents lingering on the page and prevents
            # the agent from "re-greeting" on stray ambient noise after goodbye.
            tools=[EndCallTool(delete_room=True)],
        )
        self._greeted = False

    async def on_enter(self) -> None:
        # Greet ONCE when the agent first joins. If we somehow re-enter (e.g. on
        # a transient disconnect), don't re-greet — stay quiet until the caller
        # speaks.
        if self._greeted:
            return
        self._greeted = True
        self.session.generate_reply(
            instructions=(
                "Greet the caller warmly with: "
                "'Thank you for calling San Francisco City Services. How can I help you today?'"
            )
        )

    # ---- tools ----------------------------------------------------

    @function_tool
    async def create_case(
        self,
        ctx: RunContext,
        caller_name: str,
        phone: str,
        issue_type: str,
        address: Optional[str] = None,
        description: Optional[str] = None,
    ) -> str:
        """Open a new municipal service-request case in the backend.

        Call this as soon as you have at least a caller name, phone number, and issue type.

        Args:
            caller_name: The resident's full name.
            phone: A callback phone number.
            issue_type: The type of issue (e.g. 'pothole', 'missed trash pickup', 'noise complaint').
            address: The street address or location of the issue, if known.
            description: A one-sentence description of the issue, if available.
        """
        state: CallState = ctx.userdata
        department = _department_for(issue_type)
        case = await _create_case(
            state.http,
            caller_name=caller_name,
            phone=phone,
            callback_number=phone,
            issue_type=issue_type,
            address=address,
            description=description,
            department=department,
            caller_location="San Francisco",
        )
        state.case_id = case["id"]
        state.collected.update(
            caller_name=caller_name, phone=phone, issue_type=issue_type,
            address=address, description=description, department=department,
        )
        # Mark this case as having an active live call so the dashboard can
        # render a pulsing LIVE indicator on its row.
        asyncio.create_task(_call_started(state.http, case["id"]))
        return (
            f"Case #{case['id']} opened for {caller_name} regarding {issue_type}"
            + (f" at {address}." if address else ".")
        )

    @function_tool
    async def update_case(
        self,
        ctx: RunContext,
        caller_name: Optional[str] = None,
        phone: Optional[str] = None,
        issue_type: Optional[str] = None,
        address: Optional[str] = None,
        description: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> str:
        """Update fields on the current open case (corrections or newly-collected info).

        Args:
            caller_name: Corrected resident name.
            phone: Corrected callback number.
            issue_type: Corrected/refined issue type.
            address: Updated address.
            description: A longer description.
            notes: A free-form note to append to the case.
        """
        state: CallState = ctx.userdata
        # Safety net: if the LLM jumped straight to update_case before opening
        # the case, auto-create using whatever required fields are present rather
        # than telling the resident "no case is open" (which leaves them hanging).
        if state.case_id is None:
            if caller_name and phone and issue_type:
                return await self.create_case(  # type: ignore[no-any-return]
                    ctx,
                    caller_name=caller_name,
                    phone=phone,
                    issue_type=issue_type,
                    address=address,
                    description=description,
                )
            return "No case is open yet. I need a name, phone, and issue type first."
        fields: dict = {
            k: v for k, v in dict(
                caller_name=caller_name, phone=phone, issue_type=issue_type,
                address=address, description=description, notes=notes,
            ).items() if v is not None
        }
        if issue_type and "department" not in fields:
            fields["department"] = _department_for(issue_type)
        await _patch_case(state.http, state.case_id, **fields)
        state.collected.update(fields)
        return f"Updated case #{state.case_id}."

    @function_tool
    async def lookup_case_by_phone(self, ctx: RunContext, phone: str) -> str:
        """Look up the most recent case associated with a phone number.

        After a successful lookup, the looked-up case becomes the current open
        case for the rest of this call — subsequent `update_case` and
        `update_status` calls will modify it.

        Args:
            phone: The caller's phone number (any format).
        """
        state: CallState = ctx.userdata
        from urllib.parse import quote
        try:
            r = await state.http.get(
                f"{BACKEND_URL}/cases/lookup/by-phone/{quote(phone, safe='')}",
                timeout=10,
            )
            if r.status_code == 404:
                return "I could not find a case associated with that phone number."
            r.raise_for_status()
            c = r.json()
            # Bind the looked-up case so update_case / update_status work next.
            state.case_id = c["id"]
            state.collected = {
                "caller_name": c.get("caller_name"),
                "phone": c.get("phone"),
                "issue_type": c.get("issue_type"),
                "address": c.get("address"),
                "description": c.get("description"),
                "department": c.get("department"),
            }
            asyncio.create_task(_call_started(state.http, c["id"]))
            return (
                f"Found case #{c['id']} for {c.get('caller_name') or 'the caller'}: "
                f"{c.get('issue_type') or 'a service request'}; status is {c.get('status')}. "
                f"This is now the active case — further updates will modify it."
            )
        except Exception as e:
            logger.warning("lookup_case_by_phone failed: %s", e)
            return "I'm having trouble reaching the case system right now."

    @function_tool
    async def update_status(
        self,
        ctx: RunContext,
        status: str,
    ) -> str:
        """Change the current case's status. Allowed: new, in_progress, resolved, escalated.

        Args:
            status: One of new, in_progress, resolved, escalated.
        """
        state: CallState = ctx.userdata
        if state.case_id is None:
            return "No case is open yet."
        s = status.lower().strip().replace(" ", "_")
        if s not in {"new", "in_progress", "resolved", "escalated"}:
            return f"Invalid status: {status}."
        await _patch_case(state.http, state.case_id, status=s)
        return f"Status set to {s} on case #{state.case_id}."


# ------------------------------------------------------------------
# Entrypoint
# ------------------------------------------------------------------


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()


async def entrypoint(ctx: JobContext) -> None:
    await ctx.connect()

    state = CallState(http=httpx.AsyncClient())

    session = AgentSession[CallState](
        userdata=state,
        vad=ctx.proc.userdata["vad"],
        stt=deepgram.STT(model="nova-3", language="multi"),
        llm=openai.LLM(model="gpt-4o-mini"),
        tts=cartesia.TTS(model="sonic-3"),
    )

    # ----- Stream transcript & state to backend in real time --------------

    # Lazy-init the supervisor OpenAI client so test discovery doesn't need a key.
    from openai import AsyncOpenAI as _AsyncOpenAI
    supervisor_client = _AsyncOpenAI()

    async def _run_supervisor_check(case_id: int, utterance: str) -> None:
        flagged, reason = await _supervisor_check(supervisor_client, utterance)
        if flagged:
            logger.warning("supervisor flagged: %s -- %r", reason, utterance[:80])
            await _supervisor_flag(state.http, case_id, reason, utterance)

    def _on_conversation_item(ev: ConversationItemAddedEvent) -> None:
        item = ev.item
        # Only persist ChatMessages (skip AgentHandoff etc.).
        if getattr(item, "type", None) != "message":
            return
        role_raw = getattr(item, "role", None)
        if role_raw not in ("user", "assistant"):
            return
        text = getattr(item, "text_content", None)
        if not text:
            return
        role = "caller" if role_raw == "user" else "agent"

        cid = state.case_id
        if cid is None:
            # Buffer-of-one: try again on the next event; the FE will catch up
            # via the bulk transcript on case detail.
            return
        asyncio.create_task(_append_transcript(state.http, cid, role, text))
        # Background oversight on every assistant utterance.
        if role == "agent":
            asyncio.create_task(_run_supervisor_check(cid, text))

    session.on("conversation_item_added", _on_conversation_item)

    async def _summarize_and_close(_: CloseEvent) -> None:
        if state.case_id is None:
            await state.http.aclose()
            return
        # Mark the call as ended first so the LIVE indicator turns off
        # immediately, even before the summary LLM call returns.
        await _call_ended(state.http, state.case_id)
        try:
            history = session.history.to_dict() if hasattr(session.history, "to_dict") else {}
        except Exception:
            history = {}
        transcript_lines = []
        for m in (history.get("items") or [])[-30:]:
            if m.get("type") != "message":
                continue
            role = m.get("role")
            content = m.get("content") or []
            text = " ".join([c for c in content if isinstance(c, str)])
            if text:
                transcript_lines.append(f"{role}: {text}")
        joined = "\n".join(transcript_lines)
        if joined:
            try:
                from openai import AsyncOpenAI
                client = AsyncOpenAI()
                resp = await client.chat.completions.create(
                    model="gpt-4o-mini",
                    messages=[
                        {"role": "system", "content": "Summarize the following municipal customer-service call in 2 concise sentences for staff triage. No markdown."},
                        {"role": "user", "content": joined[:4000]},
                    ],
                    temperature=0.2,
                    max_tokens=160,
                )
                summary = (resp.choices[0].message.content or "").strip()
                if summary:
                    await _set_summary(state.http, state.case_id, summary)
            except Exception as e:
                logger.warning("post-call summary failed: %s", e)
        await state.http.aclose()

    session.on("close", lambda ev: asyncio.create_task(_summarize_and_close(ev)))

    await session.start(agent=EffieAgent(), room=ctx.room)


if __name__ == "__main__":
    cli.run_app(WorkerOptions(entrypoint_fnc=entrypoint, prewarm_fnc=prewarm))
