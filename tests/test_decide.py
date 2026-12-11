"""Decision files are written after every snapshot and match the predictions log."""
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from engine.store.snapshots import read_manifest

DATA = Path(__file__).resolve().parent.parent / "data"
NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def root(tmp_path):
    if not (DATA / "manifest.jsonl").exists():
        pytest.skip("no snapshot data")
    for p in ("tables", "manifest.jsonl"):
        src = DATA / p
        (shutil.copytree if src.is_dir() else shutil.copy)(src, tmp_path / p)
    return tmp_path


@pytest.mark.slow
def test_write_decision_files(root):
    from jobs.decide import write_decision
    path = write_decision(root, NOW, log=lambda *_: None)
    latest = root / "decisions" / "latest.json"
    ts = read_manifest(root)[-1].ts
    assert path == root / "decisions" / "2026-27" / f"{ts}.json"
    assert path.read_bytes() == latest.read_bytes()
    assert json.loads(latest.read_text(encoding="utf-8"))["schema"] == 2


@pytest.mark.slow
def test_screen_matches_log(root):
    from backtest.frozen import load_frozen
    from engine.live import recommend
    from jobs.decide import write_decision
    from jobs.predict import write_predictions
    cfg, pol, _ = load_frozen()
    rec = recommend(root, NOW, cfg, pol)
    payload = json.loads(write_decision(root, NOW, rec, log=lambda *_: None)
                         .read_text(encoding="utf-8"))
    write_predictions(root, NOW, log=lambda *_: None, rec=rec)
    df = pd.read_sql("select * from predictions_log", sqlite3.connect(root / "app.sqlite"))
    assert int(df.loc[df.record_type == "captain", "element_id"].iloc[0]) == payload["captain"]["id"]
    logged = {(json.loads(x)["out"], json.loads(x)["in"])
              for x in df.loc[df.record_type == "transfer", "payload_json"]}
    assert logged == {(t["out"]["id"], t["in"]["id"]) for t in payload["transfers"]}


@pytest.mark.slow
def test_after_snapshot_daily_writes_decision(root):
    from jobs.tick import after_snapshot
    after_snapshot("daily", root, NOW)
    assert (root / "decisions" / "latest.json").exists()
    assert not (root / "app.sqlite").exists() or pd.read_sql(
        "select count(*) n from predictions_log", sqlite3.connect(root / "app.sqlite"))["n"][0] == 0


@pytest.mark.slow
def test_after_snapshot_survives_failure(root, monkeypatch, capsys):
    import jobs.decide
    from jobs.tick import after_snapshot

    def boom(*a, **k):
        raise RuntimeError("engine down")
    monkeypatch.setattr(jobs.decide, "recommend", boom)
    after_snapshot("daily", root, NOW)
    assert "::warning::" in capsys.readouterr().out


@pytest.mark.slow
def test_after_snapshot_survives_import_failure(root, monkeypatch, capsys):
    import sys
    from jobs.tick import after_snapshot
    monkeypatch.setitem(sys.modules, "jobs.decide", None)   # import raises ImportError
    after_snapshot("daily", root, NOW)
    assert "::warning::" in capsys.readouterr().out


def test_forced_refresh_runs_after_snapshot(monkeypatch, tmp_path):
    import jobs.refresh
    import jobs.tick
    calls = []
    monkeypatch.setattr(jobs.refresh, "run", lambda kind, now, client, cfg, gw=None: None)
    monkeypatch.setattr(jobs.tick, "after_snapshot", lambda kind, root, now: calls.append((kind, root)))
    jobs.refresh.main(["--kind", "pre_deadline", "--data-root", str(tmp_path)])
    assert calls == [("pre_deadline", tmp_path.resolve())]


@pytest.mark.slow
def test_rank_layer_failure_still_writes_decision(root, monkeypatch, capsys):
    import engine.rank.layer
    from jobs.decide import write_decision

    def boom(*a, **k):
        raise RuntimeError("sample broken")
    monkeypatch.setattr(engine.rank.layer, "rank_context", boom)
    path = write_decision(root, NOW, log=lambda *_: None)
    p = json.loads(path.read_text(encoding="utf-8"))
    assert p["ownership"] is None and p["schema"] == 2
    assert "::warning::rank layer failed" in capsys.readouterr().out


@pytest.mark.slow
def test_log_follows_chase_captain(root, monkeypatch):
    import engine.rank.layer
    from backtest.frozen import load_frozen
    from engine.live import recommend
    from jobs.decide import write_decision
    from jobs.predict import write_predictions
    from tests.test_decision import _rank
    cfg, pol, _ = load_frozen()
    rec = recommend(root, NOW, cfg, pol)
    monkeypatch.setattr(engine.rank.layer, "rank_context",
                        lambda root, rec, now: _rank(rec, "chase"))
    payload = json.loads(write_decision(root, NOW, rec, log=lambda *_: None)
                         .read_text(encoding="utf-8"))
    assert payload["captain"]["id"] != rec.captain
    write_predictions(root, NOW, log=lambda *_: None, rec=rec, payload=payload)
    df = pd.read_sql("select * from predictions_log", sqlite3.connect(root / "app.sqlite"))
    assert int(df.loc[df.record_type == "captain", "element_id"].iloc[0]) == payload["captain"]["id"]
    assert int(df.loc[df.record_type == "vice", "element_id"].iloc[0]) == payload["vice"]["id"]


@pytest.mark.slow
def test_after_snapshot_pre_deadline_logs_payload_captain(root, monkeypatch):
    import engine.rank.layer
    from jobs.tick import after_snapshot
    from tests.test_decision import _rank
    monkeypatch.setattr(engine.rank.layer, "rank_context",
                        lambda root, rec, now: _rank(rec, "chase"))
    after_snapshot("pre_deadline", root, NOW)
    payload = json.loads((root / "decisions" / "latest.json").read_text(encoding="utf-8"))
    df = pd.read_sql("select * from predictions_log", sqlite3.connect(root / "app.sqlite"))
    assert int(df.loc[df.record_type == "captain", "element_id"].iloc[0]) == payload["captain"]["id"]


def _rank_rows(root):
    return pd.read_sql("select * from rank_log", sqlite3.connect(root / "app.sqlite"))


@pytest.mark.slow
def test_rank_rows_written_from_v2_payload(root, monkeypatch):
    import engine.rank.layer
    from backtest.frozen import load_frozen
    from engine.live import recommend
    from jobs.decide import write_decision
    from jobs.predict import write_predictions
    from tests.test_decision import _rank
    cfg, pol, _ = load_frozen()
    rec = recommend(root, NOW, cfg, pol)
    monkeypatch.setattr(engine.rank.layer, "rank_context", lambda root, rec, now: _rank(rec))
    payload = json.loads(write_decision(root, NOW, rec, log=lambda *_: None)
                         .read_text(encoding="utf-8"))
    write_predictions(root, NOW, log=lambda *_: None, rec=rec, payload=payload)
    df = _rank_rows(root)
    assert sorted(df["kind"]) == ["chase", "differential", "protect"]
    pr = df[df.kind == "protect"].iloc[0]
    assert int(pr.element_id) == payload["captain"]["protect"]["id"]
    assert json.loads(pr.payload_json)["rank_p90"] == payload["captain"]["protect"]["rank_p90"]
    assert json.loads(pr.payload_json)["recommended"] is True


@pytest.mark.slow
def test_no_rank_rows_without_rank_block(root):
    from backtest.frozen import load_frozen
    from engine.live import recommend
    from jobs.decide import write_decision
    from jobs.predict import write_predictions
    cfg, pol, _ = load_frozen()
    rec = recommend(root, NOW, cfg, pol)
    payload = json.loads(write_decision(root, NOW, rec, log=lambda *_: None)
                         .read_text(encoding="utf-8"))
    write_predictions(root, NOW, log=lambda *_: None, rec=rec, payload=payload)
    assert _rank_rows(root).empty


def test_score_rank_log(root):
    from engine.store import db
    from engine.store.snapshots import latest_table
    from jobs.score import score_predictions
    picks = latest_table(root, "my_picks")
    gw = int(picks["event"].iloc[0])
    cap = int(picks.loc[picks["is_captain"], "element"].iloc[0])
    other = int(picks.loc[~picks["is_captain"], "element"].iloc[0])
    h = latest_table(root, "my_gw_history").set_index("event")["overall_rank"]
    change = int(h[gw - 1]) - int(h[gw])
    conn = db.connect(root / "app.sqlite")
    with conn:
        for kind, e, p10, p90 in (("protect", cap, change - 1000, change + 1000),
                                  ("chase", other, -5.0, 5.0), ("differential", 1, 0, 0)):
            conn.execute("INSERT INTO rank_log (created_at, gw, snapshot_ts, model_version, kind, "
                         "element_id, payload_json) VALUES ('t', ?, 's', 'v', ?, ?, ?)",
                         (gw, kind, e, json.dumps({"rank_p10": p10, "rank_p90": p90})))
    score_predictions(root, NOW, log=lambda *_: None)
    df = _rank_rows(root).set_index("kind")
    assert (df["actual_rank_change"] == change).all() and df["scored_at"].notna().all()
    assert df.at["protect", "in_range"] == 1
    assert pd.isna(df.at["chase", "in_range"]) and pd.isna(df.at["differential", "in_range"])


def test_chip_flag_failure_still_writes_decision(root, monkeypatch, capsys):
    import jobs.decide as decide
    def boom(*a, **k):
        raise RuntimeError("no flag")
    monkeypatch.setattr(decide, "chip_flag_for", boom)
    path = decide.write_decision(root, NOW, log=lambda *_: None)
    p = json.loads(path.read_text(encoding="utf-8"))
    assert p["chip"]["state"] == "none_left" and p["chip"]["best"] == []
    assert "chip flag failed" in capsys.readouterr().out


@pytest.mark.slow
def test_decision_chip_tile_lists_best_weeks(root):
    import time
    from jobs.decide import write_decision
    t = time.time()
    path = write_decision(root, NOW, log=lambda *_: None)
    took = time.time() - t
    p = json.loads(path.read_text(encoding="utf-8"))
    assert [b["chip"] for b in p["chip"]["best"]] == ["freehit", "bboost", "3xc"]
    assert all(b["gw"] >= 20 for b in p["chip"]["best"])
    print(f"\nmake_decision with flag: {took:.1f}s; best: {p['chip']['best']}")
    assert took < 15


def test_predict_logs_chip(root, monkeypatch):
    """The squad row records the chip the screen told you to play (Track Record scores it)."""
    import jobs.decide as decide
    from backtest.frozen import load_frozen
    from engine.chips.planner import ChipFlag
    from engine.live import recommend
    from jobs.predict import write_predictions
    cfg, pol, _ = load_frozen()
    rec = recommend(root, NOW, cfg, pol)
    for chip in ("bboost", None):
        monkeypatch.setattr(decide, "chip_flag_for",
                            lambda *a, chip=chip, **k: ChipFlag(chip, 9.0 if chip else 0.0, {}))
        payload = decide.make_decision(root, NOW, rec)
        write_predictions(root, NOW, log=lambda *_: None, rec=rec, payload=payload)
        df = pd.read_sql("select * from predictions_log order by id",
                         sqlite3.connect(root / "app.sqlite"))
        squad = json.loads(df.loc[df.record_type == "squad", "payload_json"].iloc[-1])
        assert squad["chip"] == chip


@pytest.mark.slow
def test_inputs_loaded_once(root, monkeypatch):
    """One snapshot run reads the live inputs once and shares them between its steps."""
    import engine.live as live
    import jobs.board as board
    import jobs.chips as chips
    import jobs.decide as decide
    from jobs.tick import after_snapshot
    real, calls = live.load_inputs, []

    def counted(*a, **k):
        calls.append(1)
        return real(*a, **k)
    for mod in (live, board, chips, decide):
        monkeypatch.setattr(mod, "load_inputs", counted, raising=False)
    decide.make_decision(root, NOW)
    assert len(calls) == 1
    calls.clear()
    after_snapshot("daily", root, NOW)
    assert len(calls) == 1
    for d in ("decisions", "chips", "board"):
        assert (root / d / "latest.json").exists()
