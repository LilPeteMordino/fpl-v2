"""Decide which snapshot kinds an hourly tick should take. Pure function, no I/O.

Rules (times UTC):
- pre_deadline: 10-150 min before the next deadline, once per gameweek. The first tick in
  the window takes it; the wide window is for late or skipped runs.
- post_gw: once every fixture of a started gameweek is `finished` (bonus confirmed),
  once per gameweek. Looks back two gameweeks in case a tick was missed.
- daily: first tick at/after 06:00 with no snapshot of any kind since 05:00 today.
  Skipped when pre_deadline or post_gw fires (they pull a superset).
"""
from __future__ import annotations

from datetime import datetime, time, timezone

from engine.gameweeks import gw_complete, next_deadline_event, parse_time, started_events
from engine.store.snapshots import SnapshotRecord

PRE_WINDOW_MIN = (10, 150)
DAILY_HOUR = 6


def decide(now: datetime, events: list[dict], fixtures: list[dict],
           manifest: list[SnapshotRecord]) -> dict[str, int | None]:
    """Return {kind: gameweek} for each snapshot due now (gw = target gameweek)."""
    due: dict[str, int | None] = {}

    last_post = max((r.gw for r in manifest if r.kind == "post_gw" and r.gw), default=0)
    for gw in reversed(started_events(now, events)[-2:]):
        if gw > last_post and gw_complete(gw, fixtures):
            due["post_gw"] = gw
            break

    nxt = next_deadline_event(now, events)
    if nxt is not None:
        mins = (parse_time(nxt["deadline_time"]) - now).total_seconds() / 60
        done_pre = {r.next_gw for r in manifest if r.kind == "pre_deadline"}
        if PRE_WINDOW_MIN[0] <= mins <= PRE_WINDOW_MIN[1] and nxt["id"] not in done_pre:
            due["pre_deadline"] = nxt["id"]

    if not due and now.hour >= DAILY_HOUR:
        since = datetime.combine(now.date(), time(DAILY_HOUR - 1), tzinfo=timezone.utc)
        if not any(r.time >= since for r in manifest):
            due["daily"] = None
    return due
