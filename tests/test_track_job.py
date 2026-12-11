"""The Track Record job (Step 6): replays this season and adds the live log, after each GW."""
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tests.pinned import DATA  # noqa: E402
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


def _later_snapshot(root, ts, **tables):
    """Add a newer daily snapshot holding the given tables."""
    for name, df in tables.items():
        df.assign(snapshot_ts=ts).to_parquet(
            root / "tables" / name / "2026-27" / f"{ts}_daily.parquet", index=False)


def _copy(root, tmp_path):
    out = tmp_path / "copy"
    shutil.copytree(root / "tables", out / "tables")
    shutil.copy(root / "manifest.jsonl", out / "manifest.jsonl")
    return out


def test_known_fixtures_follow_the_deadlines(root, tmp_path):
    """Each week sees the fixture list as it stood before that week's deadline."""
    from engine.history.own import known_fixtures
    from engine.store.snapshots import latest_table
    r = _copy(root, tmp_path)
    fx = latest_table(r, "fixtures")
    moved = fx[fx["event"] == 25]["id"].head(4).tolist()
    fx.loc[fx["id"].isin(moved), "event"] = 18
    _later_snapshot(r, "20261214T0600Z", fixtures=fx)       # after GW15's deadline
    at = known_fixtures(r, "2026-27")
    gw_of = lambda g: at(g).set_index("fixture").loc[moved, "gw"].tolist()  # noqa: E731
    assert gw_of(1) == gw_of(14) == gw_of(15) == [25.0] * 4
    assert gw_of(16) == gw_of(20) == [18.0] * 4


@pytest.mark.slow
def test_past_weeks_survive_a_fixture_change(root, tmp_path):
    from backtest.chip_cases import live_variant
    from backtest.frozen import load_frozen
    from engine.store.snapshots import latest_table
    from jobs.track import replay
    cfg, pol, _ = load_frozen()
    r = _copy(root, tmp_path)
    fx = latest_table(r, "fixtures")
    fx.loc[fx["id"].isin(fx[fx["event"] == 25]["id"].head(4)), "event"] = 18
    _later_snapshot(r, "20261214T0600Z", fixtures=fx)
    s = live_variant(cfg, pol)
    a, b = (replay(s, x, "2026-27", last_gw=8) for x in (root, r))
    assert a["points"].tolist() == b["points"].tolist()
    assert a["chip"].tolist() == b["chip"].tolist() and a["chip"].notna().sum() == 2


def test_track_due_when_missing_or_behind(root, tmp_path):
    from engine.store.snapshots import latest_table
    from jobs.track import averages, track_due
    r = _copy(root, tmp_path)
    assert track_due(r)                                     # nothing written yet
    f = r / "track" / "latest.json"
    f.parent.mkdir()
    f.write_text(json.dumps({"schema": 1, "gws": list(range(1, 15))}), encoding="utf-8")
    assert not track_due(r)
    ev = latest_table(r, "events")
    ev.loc[ev["id"] == 15, ["finished", "data_checked"]] = [True, False]
    _later_snapshot(r, "20261215T0600Z", events=ev)
    assert not track_due(r) and 15 not in averages(r)       # points not final yet
    ev.loc[ev["id"] == 15, "data_checked"] = True
    _later_snapshot(r, "20261216T0600Z", events=ev)
    assert track_due(r) and 15 in averages(r)
    f.write_text("not json", encoding="utf-8")
    assert track_due(r)


def test_daily_snapshot_writes_a_missing_track(root, monkeypatch):
    import jobs.board
    import jobs.chips
    import jobs.decide
    import jobs.track as track
    from jobs.tick import after_snapshot

    def skip(*a, **k):
        raise RuntimeError("not under test")
    for mod, name in ((jobs.decide, "load_inputs"), (jobs.chips, "write_plan"),
                      (jobs.board, "write_board")):
        monkeypatch.setattr(mod, name, skip)
    ran = []
    monkeypatch.setattr(track, "write_track", lambda *a, **k: ran.append(1))
    monkeypatch.setattr(track, "track_due", lambda root: True)
    after_snapshot("daily", root, NOW)
    assert ran == [1]
    monkeypatch.setattr(track, "track_due", lambda root: False)
    after_snapshot("daily", root, NOW)
    assert ran == [1]


def test_live_accuracy_uses_the_replay_rule(root):
    """Everyone whose team plays counts, including players projected 0, as in the replay."""
    import pandas as pd
    import jobs.track as track
    # ten players projected 0 who scored 50, and thirty projected in exactly the right order
    log = pd.DataFrame({"element_id": range(1, 41),
                        "projected_points": [0.0] * 10 + [1.0 + e / 10 for e in range(30)],
                        "actual_points": [50.0] * 10 + [float(e) for e in range(30)]})
    assert track.live_accuracy(log, set(range(1, 41)))["spearman"] < 0.5     # zeros count
    assert track.live_accuracy(log, set(range(11, 41)))["spearman"] == pytest.approx(1.0)
    assert pd.isna(track.live_accuracy(log, set(range(11, 35)))["spearman"])  # too few to rank
