"""Write the Decision Screen's payload for the next deadline (Steps 3-4).

    python -m jobs.decide        (also run by jobs.tick after every snapshot)

Files: <data_root>/decisions/<season>/<snapshot_ts>.json and decisions/latest.json.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from backtest.frozen import load_frozen
from engine.config import load_config
from engine.decision import build_decision
from engine.gameweeks import next_deadline_event
from engine.live import recommend
from engine.store.snapshots import latest_table, read_manifest
from jobs.predict import model_version


def make_decision(root: Path, now: datetime, rec=None) -> dict:
    root = Path(root)
    cfg, pol, h = load_frozen()
    rec = rec or recommend(root, now, cfg, pol)
    snap = read_manifest(root)[-1]
    t = {n: latest_table(root, n) for n in ("players", "teams", "fixtures", "my_chips",
                                            "chips", "events")}
    ev = t["events"]
    deadline = str(ev.loc[ev["id"] == rec.gw, "deadline_time"].iloc[0])
    rank = None
    try:
        import engine.rank.layer as layer
        rank = layer.rank_context(root, rec, now)
    except Exception as exc:  # noqa: BLE001 - the screen still works without the rank layer
        print(f"::warning::rank layer failed: {type(exc).__name__}: {exc}")
    return build_decision(rec, t["players"], t["teams"], t["fixtures"], t["my_chips"],
                          t["chips"], season=snap.season, snapshot_ts=snap.ts,
                          snapshot_kind=snap.kind, deadline=deadline,
                          model_version=model_version(h), now=now, rank=rank)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_decision(root: Path, now: datetime, rec=None, log=print) -> Path:
    root = Path(root)
    payload = make_decision(root, now, rec)
    text = json.dumps(payload, indent=1, ensure_ascii=False)
    meta = payload["meta"]
    path = root / "decisions" / meta["season"] / f"{meta['snapshot_ts']}.json"
    _write(path, text)
    _write(root / "decisions" / "latest.json", text)
    log(f"  GW{meta['gw']} decision: {payload['summary']['headline']} -> {path.name}")
    return path


def main() -> int:
    write_decision(Path(load_config().data_root), datetime.now(timezone.utc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
