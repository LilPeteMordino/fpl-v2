"""The board job (Step 6) writes the Fixtures / My Team / Explorer file after every snapshot."""
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pytest

from engine.store.snapshots import read_manifest

DATA = Path(__file__).resolve().parent.parent / "data"
NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
ROW_KEYS = {"id", "name", "team", "team_id", "pos", "price", "own", "status", "news", "xp1",
            "xp5", "xmins", "mins_label", "form5", "season_pts", "last_pts", "spark",
            "d_price", "d_own", "d_xp5", "d_pts", "avail"}


@pytest.fixture(scope="module")
def root(tmp_path_factory):
    if not (DATA / "manifest.jsonl").exists():
        pytest.skip("no snapshot data")
    tmp = tmp_path_factory.mktemp("board")
    for p in ("tables", "manifest.jsonl"):
        src = DATA / p
        (shutil.copytree if src.is_dir() else shutil.copy)(src, tmp / p)
    return tmp


@pytest.fixture(scope="module")
def board(root):
    from jobs.board import write_board
    path = write_board(root, NOW, log=lambda *_: None)
    return path, json.loads((root / "board" / "latest.json").read_text(encoding="utf-8"))


def test_write_board_files(root, board):
    path, b = board
    assert path == root / "board" / "latest.json"
    assert b["meta"]["snapshot_ts"] == read_manifest(root)[-1].ts
    assert not list((root / "board").glob("*/*.json"))          # only latest is kept
    assert b["schema"] == 1 and b["meta"]["gw"] == 15
    assert len(b["players"]) >= 600 and all(ROW_KEYS <= set(r) for r in b["players"])
    team = b["team"]
    assert sum(len(v) for v in team["xi"].values()) + len(team["bench"]) == 15
    assert len(b["grid"]["teams"]) == 20 and b["grid"]["gws"] == list(range(15, 21))
    print(f"\nboard: {b['meta']['run_seconds']}s")
    assert b["meta"]["run_seconds"] < 60
    assert any(r["d_xp5"] is not None for r in b["players"])
    assert any(r["d_price"] != 0 for r in b["players"])


def test_board_sell_marks_match_decision(board):
    _, b = board
    every = [p for v in b["team"]["xi"].values() for p in v] + b["team"]["bench"]
    assert {p["id"] for p in every if p["sell"]} == {379, 127}


@pytest.mark.slow
def test_after_snapshot_board_failure_keeps_old(root, monkeypatch, capsys):
    import jobs.board as board
    from jobs.tick import after_snapshot
    old = root / "board" / "latest.json"
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text('{"schema": 1, "old": true}', encoding="utf-8")

    def boom(*a, **k):
        raise RuntimeError("grid down")
    monkeypatch.setattr(board, "fixture_grid", boom)
    after_snapshot("daily", root, NOW)
    assert (root / "decisions" / "latest.json").exists()
    assert json.loads(old.read_text(encoding="utf-8")) == {"schema": 1, "old": True}
    assert "::warning::board failed: RuntimeError: grid down" in capsys.readouterr().out
