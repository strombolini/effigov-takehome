"""FastAPI app entrypoint.

Exposes REST + WebSocket. The agent and dashboard both talk to this app.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlmodel import Session

from . import services
from .db import get_session, init_db
from .events import ACTIVE_CALL_CASE_IDS, broker
from .geocoder import worker as geocoder_worker
from .schemas import (
    CaseCreate,
    CaseDetail,
    CaseOut,
    CaseUpdate,
    OverviewKpis,
    TokenRequest,
    TokenResponse,
    TranscriptAppend,
    TranscriptOut,
)
from .tokens import mint_token


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    app.state.loop = asyncio.get_running_loop()
    await geocoder_worker.start()
    try:
        yield
    finally:
        await geocoder_worker.stop()


app = FastAPI(title="EffiGov Backend", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=False,
)


def _loop(app: FastAPI):
    return getattr(app.state, "loop", None)


@app.get("/healthz")
def healthz():
    return {"ok": True, "subscribers": broker.subscriber_count}


# ----- cases -----------------------------------------------------------------


@app.post("/cases", response_model=CaseOut, status_code=201)
async def create_case_endpoint(
    data: CaseCreate, session: Session = Depends(get_session)
):
    case = services.create_case(session, data)
    await broker.publish({"type": "case.created", "case": services._to_out(case).model_dump(mode="json")})
    if case.address:
        geocoder_worker.enqueue(case.id)
    return services._to_out(case)


@app.get("/cases", response_model=list[CaseOut])
async def list_cases_endpoint(
    q: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    session: Session = Depends(get_session),
):
    rows = services.list_cases(session, q=q, status=status)
    return [services._to_out(c) for c in rows]


@app.get("/cases/{case_id}", response_model=CaseDetail)
async def get_case_endpoint(case_id: int, session: Session = Depends(get_session)):
    case = services.get_case(session, case_id)
    if not case:
        raise HTTPException(404, "case not found")
    return services._to_detail(case)


@app.patch("/cases/{case_id}", response_model=CaseOut)
async def patch_case_endpoint(
    case_id: int, data: CaseUpdate, session: Session = Depends(get_session)
):
    try:
        case, changed_fields, status_changed = services.update_case_and_diff(session, case_id, data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not case:
        raise HTTPException(404, "case not found")
    out = services._to_out(case).model_dump(mode="json")
    if changed_fields:
        await broker.publish({"type": "case.updated", "case": out, "changed": changed_fields})
    if status_changed:
        await broker.publish({"type": "status.changed", "case_id": case.id, "status": case.status, "case": out})
    # If the address changed, re-geocode.
    if "address" in changed_fields and case.address:
        # Reset lat/lng so the worker re-queries for the new address.
        case.lat = None
        case.lng = None
        case.geocoded_at = None
        session.add(case)
        session.commit()
        geocoder_worker.enqueue(case.id)
    return services._to_out(case)


@app.get("/cases/lookup/by-phone/{phone}", response_model=CaseOut)
async def lookup_by_phone(phone: str, session: Session = Depends(get_session)):
    case = services.get_case_by_phone(session, phone)
    if not case:
        raise HTTPException(404, "no case for that phone")
    return services._to_out(case)


@app.post("/cases/{case_id}/transcript", response_model=TranscriptOut, status_code=201)
async def append_transcript_endpoint(
    case_id: int, entry: TranscriptAppend, session: Session = Depends(get_session)
):
    t = services.append_transcript(session, case_id, entry)
    if not t:
        raise HTTPException(404, "case not found")
    await broker.publish(
        {
            "type": "transcript.appended",
            "case_id": case_id,
            "entry": {"id": t.id, "role": t.role, "text": t.text, "ts": t.ts.isoformat()},
        }
    )
    return TranscriptOut.model_validate(t)


@app.post("/cases/{case_id}/note", response_model=CaseOut)
async def add_note_endpoint(
    case_id: int, payload: dict, session: Session = Depends(get_session)
):
    note = payload.get("note") if isinstance(payload, dict) else None
    if not note:
        raise HTTPException(400, "missing 'note'")
    case = services.add_note(session, case_id, note)
    if not case:
        raise HTTPException(404, "case not found")
    out = services._to_out(case).model_dump(mode="json")
    await broker.publish({"type": "case.updated", "case": out, "changed": ["notes"]})
    return services._to_out(case)


@app.post("/cases/{case_id}/call_started", response_model=CaseOut)
async def call_started_endpoint(case_id: int, session: Session = Depends(get_session)):
    """Mark a case as having an active live voice call. The agent calls this
    when it binds a case_id (after create_case or lookup_case_by_phone)."""
    case = services.get_case(session, case_id)
    if not case:
        raise HTTPException(404, "case not found")
    ACTIVE_CALL_CASE_IDS.add(case_id)
    out = services._to_out(case).model_dump(mode="json")
    await broker.publish({"type": "call.live", "case_id": case_id, "case": out})
    return services._to_out(case)


@app.post("/cases/{case_id}/call_ended", response_model=CaseOut)
async def call_ended_endpoint(case_id: int, session: Session = Depends(get_session)):
    """Mark a case's active call as ended. Idempotent."""
    case = services.get_case(session, case_id)
    if not case:
        raise HTTPException(404, "case not found")
    ACTIVE_CALL_CASE_IDS.discard(case_id)
    out = services._to_out(case).model_dump(mode="json")
    await broker.publish({"type": "call.ended", "case_id": case_id, "case": out})
    return services._to_out(case)


@app.get("/live_calls", response_model=list[int])
async def live_calls():
    """Snapshot of case IDs that currently have an active live call. Used by
    the dashboard on first load so the LIVE badge renders correctly even if
    no WS event arrived yet."""
    return sorted(ACTIVE_CALL_CASE_IDS)


@app.post("/cases/{case_id}/supervisor_flag", response_model=CaseOut)
async def supervisor_flag_endpoint(
    case_id: int, payload: dict, session: Session = Depends(get_session)
):
    """Record a supervisor flag against a case (e.g. detected misinformation).
    Body: {"reason": "...", "utterance": "..."}"""
    reason = (payload or {}).get("reason") or ""
    utterance = (payload or {}).get("utterance") or ""
    if not reason:
        raise HTTPException(400, "missing 'reason'")
    case = services.get_case(session, case_id)
    if not case:
        raise HTTPException(404, "case not found")
    # Persist as a CaseEvent and append a note so it shows up in audit history.
    from .models import CaseEvent  # local import to avoid cycle in tests
    session.add(CaseEvent(
        case_id=case_id, kind="supervisor_flag",
        field="oversight", old_value=utterance[:200], new_value=reason[:500],
    ))
    case.notes = ((case.notes + "\n") if case.notes else "") + f"[supervisor] {reason}"
    case.updated_at = services.utcnow()
    session.commit()
    session.refresh(case)
    out = services._to_out(case).model_dump(mode="json")
    await broker.publish({"type": "supervisor.flag", "case_id": case_id, "reason": reason, "case": out})
    return services._to_out(case)


@app.post("/cases/{case_id}/summary", response_model=CaseOut)
async def set_summary_endpoint(
    case_id: int, payload: dict, session: Session = Depends(get_session)
):
    summary = payload.get("summary") if isinstance(payload, dict) else None
    if not summary:
        raise HTTPException(400, "missing 'summary'")
    case = services.set_summary(session, case_id, summary)
    if not case:
        raise HTTPException(404, "case not found")
    out = services._to_out(case).model_dump(mode="json")
    await broker.publish({"type": "case.updated", "case": out, "changed": ["summary"]})
    return services._to_out(case)


# ----- overview KPIs ---------------------------------------------------------


@app.get("/overview", response_model=OverviewKpis)
def overview(session: Session = Depends(get_session)):
    return services.compute_overview(session)


# ----- LiveKit token mint ----------------------------------------------------


@app.post("/token", response_model=TokenResponse)
def token(req: TokenRequest):
    return mint_token(identity=req.identity, room=req.room)


# ----- live streaming WS -----------------------------------------------------


@app.websocket("/ws")
async def ws_endpoint(websocket: WebSocket):
    await websocket.accept()
    q = await broker.subscribe()
    try:
        await websocket.send_json({"type": "hello", "subscribers": broker.subscriber_count})
        while True:
            event = await q.get()
            await websocket.send_json(event)
    except WebSocketDisconnect:
        pass
    finally:
        await broker.unsubscribe(q)
