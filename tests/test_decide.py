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


def test_write_decision_files(root):
    from jobs.decide import write_decision
    path = write_decision(root, NOW, log=lambda *_: None)
    latest = root / "decisions" / "latest.json"
    ts = read_manifest(root)[-1].ts
    assert path == root / "decisions" / "2026-27" / f"{ts}.json"
    assert path.read_bytes() == latest.read_bytes()
    assert json.loads(latest.read_text(encoding="utf-8"))["schema"] == 1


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


def test_after_snapshot_daily_writes_decision(root):
    from jobs.tick import after_snapshot
    after_snapshot("daily", root, NOW)
    assert (root / "decisions" / "latest.json").exists()
    assert not (root / "app.sqlite").exists() or pd.read_sql(
        "select count(*) n from predictions_log", sqlite3.connect(root / "app.sqlite"))["n"][0] == 0


def test_after_snapshot_survives_failure(root, monkeypatch, capsys):
    import jobs.decide
    from jobs.tick import after_snapshot

    def boom(*a, **k):
        raise RuntimeError("engine down")
    monkeypatch.setattr(jobs.decide, "recommend", boom)
    after_snapshot("daily", root, NOW)
    assert "::warning::" in capsys.readouterr().out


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
