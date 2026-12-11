"""Tests that check real numbers must not move when the bot adds a snapshot."""
import json
import re
import shutil
from pathlib import Path

import pytest

from tests.pinned import DATA, PIN_TS, pin


def test_pin_drops_newer_snapshots(tmp_path):
    if not (DATA / "manifest.jsonl").exists():
        pytest.skip("no snapshot data")
    src = tmp_path / "src"
    shutil.copytree(DATA, src)
    rec = json.loads((src / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    rec["ts"] = "20261216T0600Z"
    with open(src / "manifest.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    ev = sorted(src.glob("tables/events/*/*.parquet"))[-1]
    shutil.copy(ev, ev.with_name("20261216T0600Z_post_gw.parquet"))
    out = pin(src, tmp_path / "out")
    assert not list(out.rglob("*20261216*"))
    last = (out / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[-1]
    assert json.loads(last)["ts"] == PIN_TS


def test_no_test_reads_the_live_folder():
    here = Path(__file__).parent
    bad = [f.name for f in here.glob("test_*.py") if f.name != "test_pinned.py"
           and re.search(r'parent\.parent / "data"', f.read_text(encoding="utf-8"))]
    assert bad == []
