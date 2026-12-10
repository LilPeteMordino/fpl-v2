"""Live path: predictions are written for the next GW and scored after it."""
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from engine.live import estimate_free_transfers
from jobs.predict import write_predictions
from jobs.score import score_predictions

DATA = Path(__file__).resolve().parent.parent / "data"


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
    # GW2: 1, GW3: 2 (banked) -> wildcard keeps 2 -> GW4: 3 -> GW4 makes 0 -> GW5: 4 -> 1 used
    assert estimate_free_transfers(hist, chips, "2025-26", 6) == 4
