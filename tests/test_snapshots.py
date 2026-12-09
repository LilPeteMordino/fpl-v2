import os

import pandas as pd
import pytest

from engine.store import snapshots as snap
from engine.store.snapshots import SnapshotExists, load_table, read_manifest, write_snapshot


def tables():
    return {"players": pd.DataFrame({"id": [1, 2], "now_cost": [50, 60]}),
            "teams": pd.DataFrame({"id": [1], "name": ["A"]})}


def test_write_and_read_back(tmp_path):
    rec = write_snapshot(tmp_path, "20261209T0600Z", "daily", "2026-27", 14,
                         {"bootstrap": {"x": 1}}, tables(), {"next_gw": 15})
    assert rec.tables == {"players": 2, "teams": 1} and rec.next_gw == 15
    assert (tmp_path / "raw/2026-27/20261209T0600Z_daily/bootstrap.json.gz").exists()
    df = load_table(tmp_path, "players")
    assert list(df["snapshot_ts"].unique()) == ["20261209T0600Z"]
    assert [r.kind for r in read_manifest(tmp_path)] == ["daily"]
    assert not (tmp_path / ".staging").exists()


def test_never_overwrites(tmp_path):
    write_snapshot(tmp_path, "20261209T0600Z", "daily", "2026-27", 14, None, tables())
    other = {"players": pd.DataFrame({"id": [9], "now_cost": [99]})}
    with pytest.raises(SnapshotExists):
        write_snapshot(tmp_path, "20261209T0600Z", "daily", "2026-27", 14, None, other)
    assert load_table(tmp_path, "players")["id"].tolist() == [1, 2]
    assert len(read_manifest(tmp_path)) == 1


def test_same_minute_different_kind_allowed(tmp_path):
    write_snapshot(tmp_path, "20261209T0600Z", "daily", "2026-27", 14, None, tables())
    write_snapshot(tmp_path, "20261209T0600Z", "pre_deadline", "2026-27", 14, None, tables())
    assert len(read_manifest(tmp_path)) == 2
    assert len(load_table(tmp_path, "players")) == 4


def test_failure_mid_move_rolls_back(tmp_path, monkeypatch):
    real = os.replace
    calls = {"n": 0}

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("disk full")
        return real(src, dst)

    monkeypatch.setattr(snap.os, "replace", flaky)
    with pytest.raises(OSError):
        write_snapshot(tmp_path, "20261209T0600Z", "daily", "2026-27", 14,
                       {"bootstrap": {}}, tables())
    assert not list(tmp_path.rglob("*.parquet")) and not list(tmp_path.rglob("*.gz"))
    assert read_manifest(tmp_path) == []
    assert not (tmp_path / ".staging").exists()


def test_failure_while_writing_leaves_nothing(tmp_path):
    bad = {"players": pd.DataFrame({"x": [object()]})}  # pyarrow cannot serialise
    with pytest.raises(Exception):
        write_snapshot(tmp_path, "20261209T0600Z", "daily", "2026-27", 14, None, bad)
    assert not list(tmp_path.rglob("*.parquet"))
    assert read_manifest(tmp_path) == []


def test_unknown_kind_rejected(tmp_path):
    with pytest.raises(ValueError):
        write_snapshot(tmp_path, "20261209T0600Z", "hourly", "2026-27", 14, None, tables())
