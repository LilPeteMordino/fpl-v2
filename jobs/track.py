"""Write the Track Record (Step 6): you, the model's own team from GW1, the advice and the
baselines, over the gameweeks played so far.

    python -m jobs.track        (also run by jobs.tick after each finished gameweek)

File: <data_root>/track/latest.json (schema 1). The replay is deterministic, so running it
again after a new gameweek is the same as moving every team on by one week (~30 s).
"""
from __future__ import annotations

import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from backtest.chip_cases import live_variant
from backtest.frozen import load_frozen
from backtest.runner import projection_metrics, simulate
from backtest.strategies import default_strategies
from engine.config import load_config
from engine.pages.track import advice_points, build_track
from engine.store.snapshots import latest_table, read_manifest
from jobs.decide import _write
from jobs.predict import model_version


def your_season(root: Path) -> pd.DataFrame:
    h = latest_table(root, "my_gw_history")
    c = latest_table(root, "my_chips")
    chips = dict(zip(c["event"].astype(int), c["name"])) if len(c) else {}
    return pd.DataFrame({"gw": h["event"].astype(int),
                         "points": h["points"].astype(int) - h["event_transfers_cost"].astype(int),
                         "overall_rank": h["overall_rank"],
                         "chip": [chips.get(int(g)) for g in h["event"]]})


def averages(root: Path) -> dict[int, float]:
    e = latest_table(root, "events")
    e = e[e["finished"].astype(bool)]
    return {int(i): float(v) for i, v in zip(e["id"], e["average_entry_score"])}


def live_parts(root: Path, season: str) -> dict:
    """From the live log: first logged GW, the advice's points, forecast accuracy, and the
    captain hit rate from the ownership samples."""
    out = {"live_from": None, "advice": {}, "accuracy": {}, "captain_hits": {}}
    path = Path(root) / "app.sqlite"
    if path.exists():
        conn = sqlite3.connect(path)
        try:
            log = pd.read_sql("SELECT created_at, gw, record_type, element_id, projected_points, "
                              "actual_points, payload_json, scored_at FROM predictions_log", conn)
        finally:
            conn.close()
        if len(log):
            out["live_from"] = int(log["gw"].min())
            out["advice"] = advice_points(log)
            for gw in out["advice"]:
                g = log[(log["gw"] == gw) & (log["record_type"] == "player")]
                g = g[g["created_at"] == g["created_at"].max()]
                g = g[g["projected_points"] > 0].set_index("element_id")
                rho, p20 = projection_metrics(g["projected_points"],
                                              pd.Series(1, index=g.index),
                                              g["actual_points"].fillna(0).to_dict())
                out["accuracy"][gw] = {"spearman": rho, "p20": p20}
    for f in (Path(root) / "ownership" / season).glob("gw*_meta.json"):
        m = json.loads(f.read_text(encoding="utf-8"))
        if m.get("captain_hit_rate") is not None:
            out["captain_hits"][int(m["gw"])] = float(m["captain_hit_rate"])
    return out


def make_track(root: Path, now: datetime) -> dict:
    t0 = time.perf_counter()
    root = Path(root)
    cfg, pol, h = load_frozen()
    snap = read_manifest(root)[-1]
    strategies = [live_variant(cfg, pol)] + default_strategies(cfg, pol)[2:]
    replays = pd.concat([simulate(s, snap.season, data_root=str(root)) for s in strategies],
                        ignore_index=True)
    live = live_parts(root, snap.season)
    meta = {"season": snap.season, "snapshot_ts": snap.ts,
            "created_at": now.isoformat(timespec="seconds"), "model_version": model_version(h)}
    track = build_track(replays, your_season(root), averages(root), live["advice"],
                        live["live_from"], live["accuracy"], live["captain_hits"], meta)
    track["meta"]["run_seconds"] = round(time.perf_counter() - t0, 1)
    return track


def write_track(root: Path, now: datetime, log=print) -> Path:
    root = Path(root)
    track = make_track(root, now)
    path = root / "track" / "latest.json"
    _write(path, json.dumps(track, indent=1, ensure_ascii=False))
    tot = ", ".join(f"{x['name']} {x['total']}" for x in track["lines"] if x["total"] is not None)
    log(f"  track record to GW{track['gws'][-1]} ({track['meta']['run_seconds']}s): {tot}")
    return path


def main() -> int:
    write_track(Path(load_config().data_root), datetime.now(timezone.utc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
