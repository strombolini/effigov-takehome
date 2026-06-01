"""SQLModel ORM models for the EffiGov backend.

Three tables, all FK-linked:
- Case:           the canonical record of a constituent interaction
- TranscriptEntry: one row per spoken turn (caller or agent)
- CaseEvent:      audit log of state changes & noteworthy moments
"""

from datetime import datetime, timezone
from typing import List, Optional

from sqlmodel import Field, Relationship, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# Status state machine values. Kept as plain strings for SQLite simplicity.
STATUS_NEW = "new"
STATUS_IN_PROGRESS = "in_progress"
STATUS_RESOLVED = "resolved"
STATUS_ESCALATED = "escalated"
ALL_STATUSES = {STATUS_NEW, STATUS_IN_PROGRESS, STATUS_RESOLVED, STATUS_ESCALATED}


class Case(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)

    caller_name: Optional[str] = Field(default=None, index=True)
    phone: Optional[str] = Field(default=None, index=True)
    callback_number: Optional[str] = None
    address: Optional[str] = None
    caller_location: Optional[str] = None

    issue_type: Optional[str] = Field(default=None, index=True)
    description: Optional[str] = None
    department: Optional[str] = Field(default=None, index=True)
    status: str = Field(default=STATUS_NEW, index=True)
    notes: Optional[str] = None
    summary: Optional[str] = None

    # When this call ended; lets us compute resolution time KPIs.
    resolved_at: Optional[datetime] = None
    escalated: bool = Field(default=False)

    # Cached geocode of `address`. Populated asynchronously by the geocoder
    # worker so the dashboard map can render markers without doing any
    # per-case Nominatim round-trips of its own.
    lat: Optional[float] = None
    lng: Optional[float] = None
    geocoded_at: Optional[datetime] = None

    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    transcript: List["TranscriptEntry"] = Relationship(
        back_populates="case", sa_relationship_kwargs={"order_by": "TranscriptEntry.ts"}
    )
    events: List["CaseEvent"] = Relationship(
        back_populates="case", sa_relationship_kwargs={"order_by": "CaseEvent.ts"}
    )


class TranscriptEntry(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key="case.id", index=True)
    role: str  # "caller" | "agent" | "system"
    text: str
    ts: datetime = Field(default_factory=utcnow)

    case: Optional[Case] = Relationship(back_populates="transcript")


class CaseEvent(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    case_id: int = Field(foreign_key="case.id", index=True)
    # "created" | "field_changed" | "status_changed" | "note_added"
    # | "summary_set" | "supervisor_flag"
    kind: str
    field: Optional[str] = None
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    ts: datetime = Field(default_factory=utcnow)

    case: Optional[Case] = Relationship(back_populates="events")
