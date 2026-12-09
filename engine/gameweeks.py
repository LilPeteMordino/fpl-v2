"""Gameweek/deadline helpers computed from the events list (not the API's is_next flag,
which only flips at rollover)."""
from __future__ import annotations

from datetime import datetime
from typing import Iterable


def parse_time(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def next_deadline_event(now: datetime, events: Iterable[dict]) -> dict | None:
    future = [e for e in events if parse_time(e["deadline_time"]) > now]
    return min(future, key=lambda e: parse_time(e["deadline_time"]), default=None)


def started_events(now: datetime, events: Iterable[dict]) -> list[int]:
    return sorted(e["id"] for e in events if parse_time(e["deadline_time"]) <= now)


def gw_complete(gw: int, fixtures: Iterable[dict]) -> bool:
    fx = [f for f in fixtures if f.get("event") == gw]
    return bool(fx) and all(f["finished"] for f in fx)
