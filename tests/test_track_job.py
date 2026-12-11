"""The Track Record job (Step 6): replays this season and adds the live log, after each GW."""
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parent.parent / "data"
NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    if not (DATA / "manifest.jsonl").exists():
        pytest.skip("no snapshot data")
    tmp = tmp_path_factory.mktemp("track")
    for p in ("tables", "raw", "manifest.jsonl"):
        src = DATA / p
        if src.exists():
            (shutil.copytree if src.is_dir() else shutil.copy)(src, tmp / p)
    return tmp


@pytest.mark.slow
def test_write_track_totals_to_gw14(root):
    from jobs.track import write_track
    path = write_track(root, NOW, log=lambda *_: None)
    assert path == root / "track" / "latest.json"
    t = json.loads(path.read_text(encoding="utf-8"))
    tot = {x["key"]: x["total"] for x in t["lines"]}
    assert tot["you"] == 764 and tot["model"] == 793
    assert tot["B1_do_nothing"] == 640 and tot["B2_ppg_x_starts"] == 666
    assert tot["B3_last3_chaser"] == 716 and tot["advice"] is None
    assert tot["avg"] > 500
    assert t["gws"] == list(range(1, 15)) and t["replay_gws"] == list(range(1, 15))
    assert len(t["rank"]) == 14 and t["meta"]["snapshot_ts"]
    print(f"\ntrack: {t['meta']['run_seconds']}s, totals {tot}")
    assert t["meta"]["run_seconds"] < 120


def test_live_rows_join_the_replay(root, monkeypatch):
    """Once GW15 is logged and scored, advice and live accuracy appear and the replay stops."""
    import jobs.track as track
    from engine.store import db
    conn = db.connect(root / "app.sqlite")
    xi = list(range(1, 12))
    rows = [("2026-12-12T12:00:00", 14, "s", "v", "player", e, 4.0 + e / 99, "{}", 4.0 if e < 20 else 1.0, "x")
            for e in range(1, 41)]
    rows.append(("2026-12-12T12:00:00", 14, "s", "v", "captain", 1, 5.0, None, 4.0, "x"))
    rows.append(("2026-12-12T12:00:00", 14, "s", "v", "squad", None, 44.0,
                 json.dumps({"xi": xi}), None, "x"))
    with conn:
        conn.executemany("INSERT INTO predictions_log (created_at, gw, snapshot_ts, model_version,"
                         " record_type, element_id, projected_points, payload_json, actual_points,"
                         " scored_at) VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    conn.close()
    t = track.live_parts(root, "2026-27")
    assert t["live_from"] == 14 and t["advice"] == {14: 48.0}
    assert set(t["accuracy"]) == {14}
    with sqlite3.connect(root / "app.sqlite") as c:
        c.execute("DELETE FROM predictions_log")


@pytest.mark.slow
def test_after_snapshot_track_failure_keeps_old(root, monkeypatch, capsys):
    import jobs.track as track
    from jobs.tick import after_snapshot
    old = root / "track" / "latest.json"
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text('{"schema": 1, "old": true}', encoding="utf-8")

    def boom(*a, **k):
        raise RuntimeError("replay down")
    monkeypatch.setattr(track, "make_track", boom)
    after_snapshot("post_gw", root, NOW)
    assert json.loads(old.read_text(encoding="utf-8")) == {"schema": 1, "old": True}
    assert "::warning::track record failed: RuntimeError: replay down" in capsys.readouterr().out
