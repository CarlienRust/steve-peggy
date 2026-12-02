from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from core.auth.deps import AuthUser, get_current_user
from core.calendar_recurrence import (
    RECURRENCE_VALUES,
    dump_exception_keys,
    expand_calendar_events,
    occurrence_key,
    parse_exception_keys,
)
from core.limits import enforce_text_length
from core.safety.phi_guard import assert_no_phi
from core.store import catalog

router = APIRouter(prefix="/calendar", tags=["calendar"])

CALENDAR_KINDS = {
    "deadline",
    "meeting",
    "check_in",
    "ethics_renewal",
    "conference",
    "grant",
    "step",
    "aim",
    "objective",
    "other",
}


class CalendarEventCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=256)
    kind: str = "other"
    starts_at: str
    ends_at: Optional[str] = None
    notes: str = ""
    workspace_id: Optional[str] = None
    source_type: Optional[str] = None
    source_id: Optional[str] = None
    recurrence: str = "none"
    recurrence_until: Optional[str] = None


class CalendarEventUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=256)
    kind: Optional[str] = None
    starts_at: Optional[str] = None
    ends_at: Optional[str] = None
    notes: Optional[str] = None
    workspace_id: Optional[str] = None
    source_type: Optional[str] = None
    source_id: Optional[str] = None
    recurrence: Optional[str] = None
    recurrence_until: Optional[str] = None
    scope: Optional[str] = None
    occurrence_starts_at: Optional[str] = None


def _parse_recurrence(value: str | None) -> str:
    rec = (value or "none").strip() or "none"
    if rec not in RECURRENCE_VALUES:
        raise HTTPException(400, "Invalid recurrence")
    return rec


def _parse_when(value: str, label: str) -> str:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(400, f"{label} must be an ISO datetime") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


async def _check_workspace(user_id: str, workspace_id: str | None) -> None:
    if not workspace_id:
        return
    ws = await catalog.get_workspace(user_id, workspace_id)
    if not ws:
        raise HTTPException(404, "Workspace not found")


@router.get("/events")
async def list_events(
    workspace_id: Optional[str] = Query(None),
    user: AuthUser = Depends(get_current_user),
):
    await _check_workspace(user.id, workspace_id)
    events = await catalog.list_calendar_events(user.id, workspace_id=workspace_id)
    expanded = expand_calendar_events(events)
    return {"events": expanded, "count": len(expanded)}


@router.post("/events")
async def create_event(body: CalendarEventCreate, user: AuthUser = Depends(get_current_user)):
    kind = (body.kind or "other").strip()
    if kind not in CALENDAR_KINDS:
        raise HTTPException(400, "Invalid event kind")
    enforce_text_length(body.notes, max_len=4000, label="Notes")
    if body.notes:
        assert_no_phi(body.notes, label="Calendar notes")
    workspace_id = (body.workspace_id or "").strip() or None
    await _check_workspace(user.id, workspace_id)
    starts_at = _parse_when(body.starts_at, "starts_at")
    ends_at = _parse_when(body.ends_at, "ends_at") if body.ends_at else None
    recurrence = _parse_recurrence(body.recurrence)
    until = _parse_when(body.recurrence_until, "recurrence_until") if body.recurrence_until else None
    try:
        return await catalog.create_calendar_event(
            user.id,
            {
                "title": body.title.strip(),
                "kind": kind,
                "starts_at": starts_at,
                "ends_at": ends_at,
                "notes": body.notes or "",
                "workspace_id": workspace_id,
                "source_type": body.source_type,
                "source_id": body.source_id,
                "recurrence": recurrence,
                "recurrence_until": until,
            },
        )
    except Exception as exc:
        raise HTTPException(400, f"Could not save event: {exc}") from exc


async def _get_event(user_id: str, event_id: str) -> dict:
    events = await catalog.list_calendar_events(user_id, workspace_id=None)
    for event in events:
        if str(event.get("id")) == str(event_id):
            return event
    raise HTTPException(404, "Event not found")


async def _skip_occurrence(user_id: str, event: dict, occurrence_starts_at: str) -> dict:
    key = occurrence_key(_parse_when(occurrence_starts_at, "occurrence_starts_at"))
    if not key:
        raise HTTPException(400, "occurrence_starts_at must be an ISO datetime")
    keys = parse_exception_keys(event)
    keys.add(key)
    updated = await catalog.update_calendar_event(
        user_id, str(event["id"]), {"recurrence_exceptions": dump_exception_keys(keys)}
    )
    if not updated:
        raise HTTPException(404, "Event not found")
    return updated


@router.patch("/events/{event_id}")
async def patch_event(
    event_id: str, body: CalendarEventUpdate, user: AuthUser = Depends(get_current_user)
):
    fields = body.model_dump(exclude_unset=True)
    scope = (fields.pop("scope", None) or "series").strip() or "series"
    occurrence_starts_at = fields.pop("occurrence_starts_at", None)
    if "kind" in fields and fields["kind"] not in CALENDAR_KINDS:
        raise HTTPException(400, "Invalid event kind")
    if "notes" in fields and fields["notes"]:
        enforce_text_length(str(fields["notes"]), max_len=4000, label="Notes")
        assert_no_phi(str(fields["notes"]), label="Calendar notes")
    if "workspace_id" in fields:
        await _check_workspace(user.id, fields.get("workspace_id"))
    if "starts_at" in fields and fields["starts_at"]:
        fields["starts_at"] = _parse_when(str(fields["starts_at"]), "starts_at")
    if "ends_at" in fields and fields["ends_at"]:
        fields["ends_at"] = _parse_when(str(fields["ends_at"]), "ends_at")
    if "title" in fields and isinstance(fields["title"], str):
        fields["title"] = fields["title"].strip()
    if "recurrence" in fields:
        fields["recurrence"] = _parse_recurrence(fields.get("recurrence"))
    if "recurrence_until" in fields and fields["recurrence_until"]:
        fields["recurrence_until"] = _parse_when(str(fields["recurrence_until"]), "recurrence_until")
    if scope == "occurrence":
        if not occurrence_starts_at:
            raise HTTPException(400, "occurrence_starts_at is required")
        existing = await _get_event(user.id, event_id)
        rec = (existing.get("recurrence") or "none").strip() or "none"
        if rec == "none":
            updated = await catalog.update_calendar_event(user.id, event_id, fields)
            if not updated:
                raise HTTPException(404, "Event not found")
            return updated
        standalone = {
            "title": fields.get("title", existing.get("title")),
            "kind": fields.get("kind", existing.get("kind") or "other"),
            "starts_at": fields.get("starts_at") or _parse_when(str(occurrence_starts_at), "occurrence_starts_at"),
            "ends_at": fields.get("ends_at", existing.get("ends_at")),
            "notes": fields.get("notes", existing.get("notes") or ""),
            "workspace_id": fields.get("workspace_id", existing.get("workspace_id")),
            "source_type": existing.get("source_type"),
            "source_id": existing.get("source_id"),
            "recurrence": "none",
            "recurrence_until": None,
        }
        created = await catalog.create_calendar_event(user.id, standalone)
        await _skip_occurrence(user.id, existing, str(occurrence_starts_at))
        return created
    updated = await catalog.update_calendar_event(user.id, event_id, fields)
    if not updated:
        raise HTTPException(404, "Event not found")
    return updated


@router.delete("/events/{event_id}")
async def delete_event(
    event_id: str,
    user: AuthUser = Depends(get_current_user),
    scope: Optional[str] = Query("series"),
    occurrence_starts_at: Optional[str] = Query(None),
):
    if (scope or "series") == "occurrence":
        if not occurrence_starts_at:
            raise HTTPException(400, "occurrence_starts_at is required")
        existing = await _get_event(user.id, event_id)
        rec = (existing.get("recurrence") or "none").strip() or "none"
        if rec == "none":
            ok = await catalog.delete_calendar_event(user.id, event_id)
            if not ok:
                raise HTTPException(404, "Event not found")
            return {"status": "deleted", "id": event_id}
        await _skip_occurrence(user.id, existing, occurrence_starts_at)
        return {"status": "occurrence_deleted", "id": event_id}
    ok = await catalog.delete_calendar_event(user.id, event_id)
    if not ok:
        raise HTTPException(404, "Event not found")
    return {"status": "deleted", "id": event_id}
