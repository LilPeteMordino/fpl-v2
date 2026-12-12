"""A deadline without a pre-deadline snapshot is reported once, by a failed run."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

from engine.store.snapshots import SnapshotRecord
from jobs.missed import missed_gw, report

UTC = timezone.utc
D15 = datetime(2026, 12, 12, 13, 30, tzinfo=UTC)
EVENTS = [{"id": 14, "deadline_time": "2026-12-05T11:00:00Z"},
          {"id": 15, "deadline_time": "2026-12-12T13:30:00Z"},
          {"id": 16, "deadline_time": "2026-12-19T11:00:00Z"}]


def rec(kind, when, next_gw):
    return SnapshotRecord(ts=when.strftime("%Y%m%dT%H%MZ"), kind=kind, season="2026-27",
                          gw=next_gw - 1, next_gw=next_gw)


DAILY = rec("daily", D15 - timedelta(days=1), 15)
PRE = rec("pre_deadline", D15 - timedelta(hours=1), 15)
AFTER = D15 + timedelta(hours=1)


def test_missed_gw():
    assert missed_gw(AFTER, EVENTS, [DAILY]) == 15
    assert missed_gw(D15 - timedelta(minutes=5), EVENTS, [DAILY]) is None   # GW14: before our time
    assert missed_gw(AFTER, EVENTS, [DAILY, PRE]) is None
    assert missed_gw(AFTER, EVENTS, []) is None
    assert missed_gw(AFTER, EVENTS, [rec("daily", AFTER, 16)]) is None      # started after it
    assert missed_gw(AFTER, [], [DAILY]) is None


def test_reported_once(tmp_path):
    assert report(tmp_path, AFTER, EVENTS, [DAILY]) == 15
    assert (tmp_path / "missed" / "2026-27_gw15.json").exists()
    assert report(tmp_path, AFTER + timedelta(minutes=15), EVENTS, [DAILY]) is None


def test_workflow_fails_after_the_commit():
    text = (Path(__file__).resolve().parent.parent / ".github/workflows/refresh.yml"
            ).read_text(encoding="utf-8")
    check, commit, fail = (text.index(s) for s in (
        "python -m jobs.missed", "name: Commit snapshot", "name: Missed deadline"))
    assert check < commit < fail                     # the report is saved before the run fails
    assert "steps.missed.outputs.gw" in text[fail:]
    assert "python -m jobs.missed || echo" in text    # a broken check must not block the commit
