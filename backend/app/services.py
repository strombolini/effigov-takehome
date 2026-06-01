"""Service layer: pure database mutations + the shape the API + agent need.

Endpoints in main.py are responsible for broadcasting WS events after a service
call mutates state. Keeping publishing out of here means the service layer stays
synchronous and easy to test in isolation.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from sqlmodel import Session, col, or_, select

from .events import ACTIVE_CALL_CASE_IDS
from .models import (
    ALL_STATUSES,
    STATUS_ESCALATED,
    STATUS_RESOLVED,
    Case,
    CaseEvent,
    TranscriptEntry,
    utcnow,  # re-exported for endpoints that need to stamp updated_at
)
from .schemas import CaseCreate, CaseDetail, CaseOut, CaseUpdate, TranscriptAppend


def _to_out(case: Case) -> CaseOut:
    out = CaseOut.model_validate(case)
    out.is_live = case.id in ACTIVE_CALL_CASE_IDS
    return out


def _to_detail(case: Case) -> CaseDetail:
    return CaseDetail(
        **_to_out(case).model_dump(),
        transcript=[
            {"id": t.id, "role": t.role, "text": t.text, "ts": t.ts}
            for t in case.transcript
        ],
        events=[
            {
                "id": e.id,
                "kind": e.kind,
                "field": e.field,
                "old_value": e.old_value,
                "new_value": e.new_value,
                "ts": e.ts,
            }
            for e in case.events
        ],
    )


# ---------- queries ----------------------------------------------------------


def list_cases(
    session: Session, q: Optional[str] = None, status: Optional[str] = None
) -> list[Case]:
    stmt = select(Case)
    if status:
        stmt = stmt.where(Case.status == status)
    if q:
        like = f"%{q.lower()}%"
        stmt = stmt.where(
            or_(
                col(Case.caller_name).ilike(like),
                col(Case.phone).ilike(like),
                col(Case.issue_type).ilike(like),
                col(Case.description).ilike(like),
                col(Case.address).ilike(like),
                col(Case.department).ilike(like),
            )
        )
    stmt = stmt.order_by(Case.created_at.desc())
    return list(session.exec(stmt).all())


def get_case(session: Session, case_id: int) -> Optional[Case]:
    return session.get(Case, case_id)


def _digits(s: Optional[str]) -> str:
    return "".join(ch for ch in (s or "") if ch.isdigit())


def _levenshtein(a: str, b: str, max_d: int = 1) -> int:
    """Iterative Levenshtein with an early-exit ceiling. Good for short strings."""
    if abs(len(a) - len(b)) > max_d:
        return max_d + 1
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        curr = [i] + [0] * len(b)
        row_min = i
        for j, cb in enumerate(b, 1):
            cost = 0 if ca == cb else 1
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
            if curr[j] < row_min:
                row_min = curr[j]
        if row_min > max_d:
            return max_d + 1
        prev = curr
    return prev[-1]


def get_case_by_phone(session: Session, phone: str) -> Optional[Case]:
    """Look up by phone tolerantly. The caller's number arrives over STT, which
    occasionally inserts/drops a digit or adds a spurious country code, so we
    cascade through a few tiers:
      1. Exact string match (fast path).
      2. Exact digits-only match on phone or callback_number.
      3. Last-10-digits suffix match (absorbs a spurious "1" country code).
      4. Levenshtein-1 on the 10-digit form (one inserted/deleted/swapped digit).
      5. Last-7-digits local-number match (NXX-XXXX) — same area code unlikely.
    """
    target = _digits(phone)
    if not target:
        return None
    # 1) Exact match (raw string).
    hit = session.exec(
        select(Case).where(Case.phone == phone).order_by(Case.created_at.desc())
    ).first()
    if hit:
        return hit

    all_cases = list(session.exec(select(Case).order_by(Case.created_at.desc())).all())

    def candidates(c: Case) -> tuple[str, str]:
        return _digits(c.phone), _digits(c.callback_number)

    # 2) Exact digits match.
    for c in all_cases:
        cp, cb = candidates(c)
        if cp == target or cb == target:
            return c

    # 3) Last-10 suffix match.
    target10 = target[-10:] if len(target) >= 10 else target
    for c in all_cases:
        cp, cb = candidates(c)
        if (cp and cp[-10:] == target10) or (cb and cb[-10:] == target10):
            return c

    # 4) Levenshtein-1 on the 10-digit form.
    for c in all_cases:
        cp, cb = candidates(c)
        cp10 = cp[-10:] if len(cp) >= 10 else cp
        cb10 = cb[-10:] if len(cb) >= 10 else cb
        if (cp10 and _levenshtein(cp10, target10, 1) <= 1) or (
            cb10 and _levenshtein(cb10, target10, 1) <= 1
        ):
            return c

    # 5) Last-7 (local number) match. Loose but useful when STT mangles area code.
    target7 = target[-7:] if len(target) >= 7 else target
    for c in all_cases:
        cp, cb = candidates(c)
        if (cp and cp[-7:] == target7) or (cb and cb[-7:] == target7):
            return c
    return None


# ---------- mutations --------------------------------------------------------


def create_case(session: Session, data: CaseCreate) -> Case:
    case = Case(**data.model_dump(exclude_unset=True))
    session.add(case)
    session.flush()
    session.add(CaseEvent(case_id=case.id, kind="created", new_value=str(case.id)))
    session.commit()
    session.refresh(case)
    return case


def update_case_and_diff(
    session: Session, case_id: int, data: CaseUpdate
) -> tuple[Optional[Case], list[str], bool]:
    """Apply updates; return (case, changed_field_names, status_changed)."""
    case = session.get(Case, case_id)
    if not case:
        return None, [], False
    payload = data.model_dump(exclude_unset=True)
    if "status" in payload and payload["status"] not in ALL_STATUSES:
        raise ValueError(f"invalid status: {payload['status']}")

    changed: list[tuple[str, str | None, str | None]] = []
    status_changed = False
    for field, new_val in payload.items():
        old_val = getattr(case, field)
        if old_val != new_val:
            changed.append(
                (
                    field,
                    str(old_val) if old_val is not None else None,
                    str(new_val) if new_val is not None else None,
                )
            )
            setattr(case, field, new_val)
            if field == "status":
                status_changed = True
                if new_val == STATUS_RESOLVED:
                    case.resolved_at = utcnow()
                if new_val == STATUS_ESCALATED:
                    case.escalated = True

    if not changed:
        return case, [], False

    case.updated_at = utcnow()
    for field, old_v, new_v in changed:
        kind = "status_changed" if field == "status" else "field_changed"
        session.add(
            CaseEvent(case_id=case.id, kind=kind, field=field, old_value=old_v, new_value=new_v)
        )
    session.commit()
    session.refresh(case)
    return case, [c[0] for c in changed], status_changed


def update_case(session: Session, case_id: int, data: CaseUpdate) -> Optional[Case]:
    case, _, _ = update_case_and_diff(session, case_id, data)
    return case


def append_transcript(
    session: Session, case_id: int, entry: TranscriptAppend
) -> Optional[TranscriptEntry]:
    case = session.get(Case, case_id)
    if not case:
        return None
    t = TranscriptEntry(
        case_id=case_id,
        role=entry.role,
        text=entry.text,
        ts=entry.ts or utcnow(),
    )
    session.add(t)
    case.updated_at = utcnow()
    session.commit()
    session.refresh(t)
    return t


def add_note(session: Session, case_id: int, note: str) -> Optional[Case]:
    case = session.get(Case, case_id)
    if not case:
        return None
    case.notes = (case.notes + "\n" + note) if case.notes else note
    case.updated_at = utcnow()
    session.add(CaseEvent(case_id=case_id, kind="note_added", new_value=note))
    session.commit()
    session.refresh(case)
    return case


def set_summary(session: Session, case_id: int, summary: str) -> Optional[Case]:
    case = session.get(Case, case_id)
    if not case:
        return None
    case.summary = summary
    case.updated_at = utcnow()
    session.add(CaseEvent(case_id=case_id, kind="summary_set", new_value=summary[:200]))
    session.commit()
    session.refresh(case)
    return case


# ---------- overview KPIs ----------------------------------------------------


def compute_overview(session: Session) -> dict[str, Any]:
    cases = list(session.exec(select(Case)).all())
    total = len(cases)
    if total == 0:
        return {
            "total_calls": 0,
            "resolved_independently_pct": 0.0,
            "escalated_pct": 0.0,
            "median_resolution_minutes": 0.0,
            "top_departments": [],
            "call_volume": [],
            "case_types": [],
        }
    resolved = [c for c in cases if c.status == STATUS_RESOLVED and not c.escalated]
    escalated = [c for c in cases if c.escalated or c.status == STATUS_ESCALATED]

    durations_min = []
    for c in resolved:
        if c.resolved_at and c.created_at:
            start = c.created_at if c.created_at.tzinfo else c.created_at.replace(tzinfo=timezone.utc)
            end = c.resolved_at if c.resolved_at.tzinfo else c.resolved_at.replace(tzinfo=timezone.utc)
            durations_min.append((end - start).total_seconds() / 60.0)
    durations_min.sort()
    median = durations_min[len(durations_min) // 2] if durations_min else 0.0

    dept_counts: dict[str, int] = {}
    for c in cases:
        if c.department:
            dept_counts[c.department] = dept_counts.get(c.department, 0) + 1
    top_departments = [
        {"department": d, "count": n}
        for d, n in sorted(dept_counts.items(), key=lambda x: -x[1])
    ]

    type_counts: dict[str, int] = {}
    for c in cases:
        key = (c.issue_type or "Other").strip().title()
        type_counts[key] = type_counts.get(key, 0) + 1
    case_types = [
        {"type": t, "count": n}
        for t, n in sorted(type_counts.items(), key=lambda x: -x[1])
    ][:8]

    vol: dict[str, int] = {}
    for c in cases:
        d = c.created_at.astimezone(timezone.utc).date().isoformat()
        vol[d] = vol.get(d, 0) + 1
    call_volume = [{"date": d, "count": vol[d]} for d in sorted(vol.keys())]

    return {
        "total_calls": total,
        "resolved_independently_pct": round(100.0 * len(resolved) / total, 1),
        "escalated_pct": round(100.0 * len(escalated) / total, 1),
        "median_resolution_minutes": round(median, 1),
        "top_departments": top_departments,
        "call_volume": call_volume,
        "case_types": case_types,
    }


__all__ = [
    "list_cases",
    "get_case",
    "get_case_by_phone",
    "create_case",
    "update_case",
    "update_case_and_diff",
    "append_transcript",
    "add_note",
    "set_summary",
    "compute_overview",
    "_to_out",
    "_to_detail",
]
