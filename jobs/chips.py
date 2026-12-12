"""Write the chip plan (Step 5) for the next deadline.

    python -m jobs.chips        (also run by jobs.tick after every snapshot)

Files: <data_root>/chips/<season>/<snapshot_ts>.json and chips/latest.json (schema 1).
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from backtest.frozen import load_frozen
from engine.chips.planner import build_plan
from engine.config import load_config
from engine.live import load_inputs, project_gws
from engine.overrides import overrides_hash
from engine.store.snapshots import latest_table, read_manifest
from jobs.decide import _write
from jobs.predict import model_version


def make_plan(root: Path, now: datetime, inp=None) -> dict:
    root = Path(root)
    cfg, pol, h = load_frozen()
    inp = inp or load_inputs(root, now)
    gws = list(range(inp.gw, 39))
    X = project_gws(inp, cfg, gws).pivot(index="element", columns="gw", values="xpts")
    t = {n: latest_table(root, n) for n in ("fixtures", "teams", "my_chips", "chips")}
    snap = read_manifest(root)[-1]
    plan = build_plan(inp, X, t["fixtures"], t["teams"], t["my_chips"], t["chips"], pol,
                      model_version(h), snap.ts, now)
    plan["meta"]["overrides"] = overrides_hash(root)
    return plan


def write_plan(root: Path, now: datetime, log=print, inp=None) -> Path:
    root = Path(root)
    plan = make_plan(root, now, inp)
    text = json.dumps(plan, indent=1, ensure_ascii=False)
    meta = plan["meta"]
    path = root / "chips" / meta["season"] / f"{meta['snapshot_ts']}.json"
    _write(path, text)
    _write(root / "chips" / "latest.json", text)
    log(f"  GW{meta['gw']} chip plan ({meta['run_seconds']}s) -> {path.name}")
    return path


def main() -> int:
    write_plan(Path(load_config().data_root), datetime.now(timezone.utc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
