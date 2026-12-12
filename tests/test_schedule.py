from datetime import datetime, timedelta, timezone

import pytest

from engine.store.snapshots import SnapshotRecord
from jobs.schedule import decide

UTC = timezone.utc
DEADLINE = datetime(2026, 12, 12, 13, 30, tzinfo=UTC)


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def events(deadline15=DEADLINE):
    return [
        {"id": 13, "deadline_time": "2026-11-28T13:30:00Z"},
        {"id": 14, "deadline_time": "2026-12-05T11:00:00Z"},
        {"id": 15, "deadline_time": iso(deadline15)},
        {"id": 16, "deadline_time": "2026-12-19T13:30:00Z"},
    ]


def fixtures(gw14_finished=True, gw13_finished=True):
    return ([{"event": 13, "finished": gw13_finished}] * 2
            + [{"event": 14, "finished": True}, {"event": 14, "finished": gw14_finished}]
            + [{"event": 15, "finished": False}, {"event": None, "finished": False}])


def rec(kind, when, gw=14, next_gw=15):
    return SnapshotRecord(ts=when.strftime("%Y%m%dT%H%MZ"), kind=kind, season="2026-27",
                          gw=gw, next_gw=next_gw)


DONE = [rec("post_gw", datetime(2026, 12, 8, 23, tzinfo=UTC), gw=14),
        rec("post_gw", datetime(2026, 12, 1, 23, tzinfo=UTC), gw=13)]


@pytest.mark.parametrize("mins,fires", [(9, False), (10, True), (59, True), (95, True), (150, True),
                                        (151, False)])
def test_pre_deadline_window_edges(mins, fires):
    now = DEADLINE - timedelta(minutes=mins)
    due = decide(now, events(), fixtures(), DONE)
    assert ("pre_deadline" in due) is fires
    if fires:
        assert due["pre_deadline"] == 15


def test_no_double_fire():
    now = DEADLINE - timedelta(minutes=80)
    m = DONE + [rec("pre_deadline", DEADLINE - timedelta(minutes=140))]
    assert "pre_deadline" not in decide(now, events(), fixtures(), m)


def test_moved_deadline_is_honoured():
    moved = DEADLINE + timedelta(days=1)
    now = DEADLINE - timedelta(minutes=90)
    assert "pre_deadline" not in decide(now, events(moved), fixtures(), DONE)
    assert "pre_deadline" in decide(moved - timedelta(minutes=90), events(moved), fixtures(), DONE)


def test_post_gw_waits_for_last_fixture():
    now = datetime(2026, 12, 8, 22, tzinfo=UTC)
    m = [DONE[1]]
    assert "post_gw" not in decide(now, events(), fixtures(gw14_finished=False), m)
    assert decide(now, events(), fixtures(), m)["post_gw"] == 14


def test_post_gw_catches_up_missed_gameweek():
    # GW15 deadline has passed but GW14 post_gw was never taken
    now = DEADLINE + timedelta(hours=1)
    m = [DONE[1]]
    assert decide(now, events(), fixtures(), m)["post_gw"] == 14


def test_post_gw_never_goes_backwards():
    # first-ever post_gw was GW14; GW13 must not be fetched afterwards
    now = datetime(2026, 12, 9, 21, tzinfo=UTC)
    m = [rec("post_gw", datetime(2026, 12, 9, 20, 29, tzinfo=UTC), gw=14)]
    assert "post_gw" not in decide(now, events(), fixtures(), m)


def test_daily_once_per_day_after_6():
    day = datetime(2026, 12, 9, tzinfo=UTC)
    assert decide(day.replace(hour=5, minute=30), events(), fixtures(), DONE) == {}
    assert decide(day.replace(hour=6, minute=10), events(), fixtures(), DONE) == {"daily": None}
    m = DONE + [rec("daily", day.replace(hour=6, minute=10))]
    assert decide(day.replace(hour=9), events(), fixtures(), m) == {}


def test_daily_suppressed_when_pre_deadline_fires():
    now = DEADLINE - timedelta(minutes=90)  # 12:00 UTC, no daily yet today
    due = decide(now, events(), fixtures(), DONE)
    assert due == {"pre_deadline": 15}
