"""The chip plan job writes a plan after every snapshot and never blocks the decision."""
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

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
def test_write_plan_files(root):
    from jobs.chips import write_plan
    path = write_plan(root, NOW, log=lambda *_: None)
    latest = root / "chips" / "latest.json"
    snap = read_manifest(root)[-1]
    assert path == root / "chips" / snap.season / f"{snap.ts}.json"
    assert path.read_text(encoding="utf-8") == latest.read_text(encoding="utf-8")
    plan = json.loads(latest.read_text(encoding="utf-8"))
    assert plan["schema"] == 1 and plan["meta"]["gw"] == 15
    assert [w["gw"] for w in plan["weeks"]] == list(range(15, 39))
    assert all(c["window"][0] >= 20 or c["used_gw"] for c in plan["chips"])
    assert plan["wildcard"]["gw"] == 20 and len(plan["wildcard"]["squad"]) == 15
    print(f"\nchip plan: {plan['meta']['run_seconds']}s")
    assert plan["meta"]["run_seconds"] < 120


@pytest.mark.slow
def test_after_snapshot_chip_failure_keeps_old_plan(root, monkeypatch, capsys):
    import jobs.chips as chips
    from jobs.tick import after_snapshot
    old = root / "chips" / "latest.json"
    old.parent.mkdir(parents=True)
    old.write_text('{"schema": 1, "old": true}', encoding="utf-8")
    def boom(*a, **k):
        raise RuntimeError("solver down")
    monkeypatch.setattr(chips, "build_plan", boom)
    after_snapshot("daily", root, NOW)
    assert (root / "decisions" / "latest.json").exists()
    assert json.loads(old.read_text(encoding="utf-8")) == {"schema": 1, "old": True}
    assert "::warning::chip plan failed: RuntimeError: solver down" in capsys.readouterr().out
