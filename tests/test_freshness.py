from datetime import datetime, timedelta, timezone

from engine.freshness import status
from engine.store.snapshots import SnapshotRecord

UTC = timezone.utc
DEADLINE = datetime(2026, 12, 12, 13, 30, tzinfo=UTC)
EVENTS = [{"id": 15, "deadline_time": "2026-12-12T13:30:00Z"}]


def rec(kind, when, next_gw=15):
    return SnapshotRecord(ts=when.strftime("%Y%m%dT%H%MZ"), kind=kind, season="2026-27",
                          gw=14, next_gw=next_gw)


def test_fresh():
    now = datetime(2026, 12, 10, 12, tzinfo=UTC)
    s = status(now, [rec("daily", now - timedelta(hours=6))], EVENTS)
    assert not s["stale"] and s["age_hours"] == 6.0 and s["next_gw"] == 15


def test_no_snapshots_is_stale():
    assert status(datetime(2026, 12, 10, tzinfo=UTC), [], EVENTS)["stale"]


def test_old_snapshot_is_stale():
    now = datetime(2026, 12, 10, 12, tzinfo=UTC)
    s = status(now, [rec("daily", now - timedelta(hours=30))], EVENTS)
    assert s["stale"] and "30h" in s["reasons"][0]


def test_missing_pre_deadline_close_to_deadline_is_stale():
    now = DEADLINE - timedelta(minutes=45)
    m = [rec("daily", now - timedelta(hours=2))]
    assert status(now, m, EVENTS)["stale"]
    m.append(rec("pre_deadline", DEADLINE - timedelta(minutes=100)))
    s = status(now, m, EVENTS)
    assert not s["stale"] and s["pre_deadline_done"]
