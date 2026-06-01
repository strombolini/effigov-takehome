"""Pydantic request/response schemas. Kept separate from ORM models so the API
contract can evolve independently of the storage layer.
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class CaseCreate(BaseModel):
    caller_name: Optional[str] = None
    phone: Optional[str] = None
    callback_number: Optional[str] = None
    address: Optional[str] = None
    caller_location: Optional[str] = None
    issue_type: Optional[str] = None
    description: Optional[str] = None
    department: Optional[str] = None


class CaseUpdate(BaseModel):
    caller_name: Optional[str] = None
    phone: Optional[str] = None
    callback_number: Optional[str] = None
    address: Optional[str] = None
    caller_location: Optional[str] = None
    issue_type: Optional[str] = None
    description: Optional[str] = None
    department: Optional[str] = None
    status: Optional[str] = None
    notes: Optional[str] = None
    summary: Optional[str] = None


class TranscriptAppend(BaseModel):
    role: str = Field(..., pattern="^(caller|agent|system)$")
    text: str
    ts: Optional[datetime] = None


class TranscriptOut(BaseModel):
    id: int
    role: str
    text: str
    ts: datetime

    model_config = {"from_attributes": True}


class CaseEventOut(BaseModel):
    id: int
    kind: str
    field: Optional[str] = None
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    ts: datetime

    model_config = {"from_attributes": True}


class CaseOut(BaseModel):
    id: int
    caller_name: Optional[str] = None
    phone: Optional[str] = None
    callback_number: Optional[str] = None
    address: Optional[str] = None
    caller_location: Optional[str] = None
    issue_type: Optional[str] = None
    description: Optional[str] = None
    department: Optional[str] = None
    status: str
    notes: Optional[str] = None
    summary: Optional[str] = None
    resolved_at: Optional[datetime] = None
    escalated: bool
    is_live: bool = False  # True while a voice agent is actively on this case
    lat: Optional[float] = None
    lng: Optional[float] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CaseDetail(CaseOut):
    transcript: list[TranscriptOut] = []
    events: list[CaseEventOut] = []


class TokenRequest(BaseModel):
    identity: Optional[str] = None
    room: Optional[str] = None


class TokenResponse(BaseModel):
    token: str
    url: str
    room: str
    identity: str


class OverviewKpis(BaseModel):
    total_calls: int
    resolved_independently_pct: float
    escalated_pct: float
    median_resolution_minutes: float
    top_departments: list[dict]
    call_volume: list[dict]  # [{date, count}]
    case_types: list[dict] = []  # [{type, count}]
