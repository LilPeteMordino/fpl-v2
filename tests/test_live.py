"""Live path: predictions are written for the next GW and scored after it."""
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from engine.live import estimate_free_transfers
from jobs.predict import write_predictions
from jobs.score import score_predictions

from tests.pinned import DATA  # noqa: E402


@pytest.fixture
def root(tmp_path):
    """Copy of the real snapshot data (no network)."""
    if not (DATA / "manifest.jsonl").exists():
        pytest.skip("no snapshot data")
    for p in ("tables", "manifest.jsonl"):
        src = DATA / p
        (shutil.copytree if src.is_dir() else shutil.copy)(src, tmp_path / p)
    return tmp_path


def test_predictions_written_for_next_gw(root):
    now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    n = write_predictions(root, now, log=lambda *_: None)
    conn = sqlite3.connect(root / "app.sqlite")
    df = pd.read_sql("select * from predictions_log", conn)
    assert n == len(df) and df["gw"].eq(15).all()
    kinds = df["record_type"].value_counts()
    assert kinds["player"] > 500 and kinds["captain"] == 1 and kinds["squad"] == 1
    assert df.loc[df.record_type == "player", "projected_points"].between(0, 25).all()
    assert df["model_version"].str.contains(r"\+").all()


def test_scoring_skips_unfinished_gw(root):
    now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    write_predictions(root, now, log=lambda *_: None)
    assert score_predictions(root, now, log=lambda *_: None) == 0   # GW15 not played yet


def test_estimate_free_transfers_with_chips():
    hist = pd.DataFrame({"event": [1, 2, 3, 4, 5], "event_transfers": [0, 0, 3, 0, 1]})
    chips = pd.DataFrame({"event": [3], "name": ["wildcard"]})
    # GW2: 1, GW3: 2 (banked) -> wildcard keeps 2, no +1 -> GW4: 2 -> GW4 makes 0 -> GW5: 3
    # -> 1 used -> GW6: 3
    assert estimate_free_transfers(hist, chips, "2025-26", 6) == 3


def test_estimate_free_transfers_real_history():
    """The user's own season: Free Hit GW9, Wildcard GW13. Every hit FPL charged matches
    this count, and FPL showed 2 free transfers before GW15."""
    from engine.store.snapshots import latest_table
    hist, chips = latest_table(DATA, "my_gw_history"), latest_table(DATA, "my_chips")
    assert estimate_free_transfers(hist, chips, "2026-27", 15) == 2
    full = pd.concat([hist, pd.DataFrame({"event": [15], "event_transfers": [2]})])
    assert estimate_free_transfers(full, chips, "2026-27", 16) == 1


NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)


def test_recommend_unchanged_by_refactor(root):
    """Values captured from recommend before the Step 5 refactor (data as of GW14)."""
    from backtest.frozen import load_frozen
    from engine.live import recommend
    cfg, pol, _ = load_frozen()
    r = recommend(root, NOW, cfg, pol)
    assert r.gw == 15
    assert sorted(r.squad) == [4, 68, 79, 112, 115, 124, 249, 279, 334, 366, 385, 411, 453,
                               480, 496]
    assert (r.outs, r.ins, r.captain, round(r.gain, 3)) == ([379, 127], [480, 249], 411, 1.568)
    assert (r.free_transfers, r.bank) == (2, 0)


def test_project_gws_to_38(root):
    from backtest.frozen import load_frozen
    from engine.live import load_inputs, project_gws
    cfg, _, _ = load_frozen()
    inp = load_inputs(root, NOW)
    proj = project_gws(inp, cfg, list(range(15, 39)))
    X = proj.pivot(index="element", columns="gw", values="xpts")
    assert list(X.columns) == list(range(15, 39))
    assert X.min().min() >= 0 and X.max().max() <= 30
    assert inp.gw == 15 and len(inp.squad) == 15 and "web_name" in proj


def test_predictions_log_moves_made(root):
    from engine.overrides import overrides_path
    overrides_path(root).write_text(
        '[[transfer]]\ngw = 15\nout = "Gomez"\nin = "Gibbs-White"\n'
        '[[transfer]]\ngw = 15\nout = "Isak"\nin = "Barry"\n', encoding="utf-8")
    write_predictions(root, datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc), log=lambda *_: None)
    df = pd.read_sql("select * from predictions_log", sqlite3.connect(root / "app.sqlite"))
    payload = json.loads(df.loc[df.record_type == "squad", "payload_json"].iloc[0])
    assert payload["made"] == [[127, 480], [379, 249]] and payload["made_hits"] == 0
