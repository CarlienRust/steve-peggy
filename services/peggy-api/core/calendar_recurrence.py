"""Expand stored calendar series into display occurrences. Series stay one DB row."""

from __future__ import annotations

import json
from calendar import monthrange
from datetime import datetime, timedelta, timezone
from typing import Any

RECURRENCE_VALUES = frozenset({"none", "weekly", "monthly", "yearly"})
MAX_OCCURRENCES = 104


def _parse(iso: str | None) -> datetime | None:
    if not iso:
        return None
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _iso(dt: datetime) -> str:
    return dt.isoformat()


def _add_months(dt: datetime, months: int) -> datetime:
    year = dt.year + (dt.month - 1 + months) // 12
    month = (dt.month - 1 + months) % 12 + 1
    day = min(dt.day, monthrange(year, month)[1])
    return dt.replace(year=year, month=month, day=day)


def _next(dt: datetime, recurrence: str) -> datetime:
    if recurrence == "weekly":
        return dt + timedelta(days=7)
    if recurrence == "monthly":
        return _add_months(dt, 1)
    if recurrence == "yearly":
        return _add_months(dt, 12)
    return dt


def occurrence_key(iso: str | None) -> str | None:
    dt = _parse(iso)
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def parse_exception_keys(event: dict[str, Any]) -> set[str]:
    raw = event.get("recurrence_exceptions") or []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            raw = []
    if not isinstance(raw, list):
        return set()
    keys: set[str] = set()
    for item in raw:
        key = occurrence_key(str(item) if item is not None else None)
        if key:
            keys.add(key)
    return keys


def dump_exception_keys(keys: set[str]) -> list[str]:
    return sorted(keys)


def expand_calendar_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for event in events:
        rec = (event.get("recurrence") or "none").strip() or "none"
        start = _parse(event.get("starts_at"))
        if rec not in RECURRENCE_VALUES or rec == "none" or start is None:
            out.append(event)
            continue
        skipped = parse_exception_keys(event)
        until = _parse(event.get("recurrence_until"))
        end = _parse(event.get("ends_at"))
        duration = (end - start) if end else None
        current = start
        count = 0
        series_start = event.get("starts_at")
        while count < MAX_OCCURRENCES:
            if until and current > until:
                break
            key = occurrence_key(_iso(current))
            if key and key not in skipped:
                copy = dict(event)
                copy["starts_at"] = _iso(current)
                if duration is not None:
                    copy["ends_at"] = _iso(current + duration)
                copy["occurrence_index"] = count
                copy["series_starts_at"] = series_start
                copy["occurrence_starts_at"] = _iso(current)
                out.append(copy)
            count += 1
            nxt = _next(current, rec)
            if nxt <= current:
                break
            current = nxt
    out.sort(key=lambda e: str(e.get("starts_at") or ""))
    return out
