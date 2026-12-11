"""Fill actual_points in predictions_log for finished gameweeks.

    python -m jobs.score      (also run by jobs.tick after each post_gw snapshot)
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from engine.config import load_config
from engine.store import db
from engine.store.snapshots import load_table, read_manifest


def score_predictions(root: Path, now: datetime, log=print) -> int:
    done_gws = {r.gw for r in read_manifest(root) if r.kind == "post_gw"}
    conn = db.connect(root / "app.sqlite")
    pending = [g for (g,) in conn.execute(
        "SELECT DISTINCT gw FROM predictions_log WHERE scored_at IS NULL")]
    todo = [g for g in pending if g in done_gws]
    stamp = now.isoformat(timespec="seconds")
    n_rank = score_rank_log(conn, root, done_gws, stamp, log)
    if not todo:
        return n_rank
    hist = load_table(root, "element_history")
    hist = hist.sort_values("snapshot_ts").drop_duplicates(["element", "fixture"], keep="last")
    n = 0
    with conn:
        for g in todo:
            pts = hist[hist["round"] == g].groupby("element")["total_points"].sum()
            for e, p in pts.items():
                n += conn.execute(
                    "UPDATE predictions_log SET actual_points=?, scored_at=? WHERE gw=? AND "
                    "element_id=? AND record_type IN ('player','captain','vice','transfer')",
                    (float(p), stamp, g, int(e))).rowcount
            conn.execute("UPDATE predictions_log SET scored_at=? WHERE gw=? AND scored_at IS NULL",
                         (stamp, g))
    log(f"  scored {n} prediction rows for GW {todo}")
    return n


def score_rank_log(conn, root: Path, done_gws: set, stamp: str, log=print) -> int:
    """Step 4: your actual overall-rank change for each finished GW, and whether it fell in
    the predicted p10-p90 range for the captain you actually picked."""
    pending = [g for (g,) in conn.execute(
        "SELECT DISTINCT gw FROM rank_log WHERE scored_at IS NULL")]
    todo = [g for g in pending if g in done_gws]
    if not todo:
        return 0
    hist = load_table(root, "my_gw_history")
    hist = hist.sort_values("snapshot_ts").drop_duplicates("event", keep="last")
    ranks = hist.set_index("event")["overall_rank"]
    picks = load_table(root, "my_picks")
    n = 0
    with conn:
        for g in todo:
            if g not in ranks.index or g - 1 not in ranks.index:
                continue
            change = float(ranks[g - 1]) - float(ranks[g])
            pg = picks[picks["event"] == g]
            pg = pg[pg["snapshot_ts"] == pg["snapshot_ts"].max()] if len(pg) else pg
            caps = pg.loc[pg["is_captain"].astype(bool), "element"]
            cap = int(caps.iloc[0]) if len(caps) else None
            rows = conn.execute("SELECT id, kind, element_id, payload_json FROM rank_log "
                                "WHERE gw=? AND scored_at IS NULL", (g,)).fetchall()
            for rid, kind, el, pj in rows:
                in_range = None
                if kind in ("protect", "chase") and el == cap and pj:
                    b = json.loads(pj)
                    in_range = int(b["rank_p10"] <= change <= b["rank_p90"])
                conn.execute("UPDATE rank_log SET actual_rank_change=?, in_range=?, scored_at=? "
                             "WHERE id=?", (change, in_range, stamp, rid))
                n += 1
    log(f"  scored {n} rank rows for GW {todo}")
    return n


def main() -> int:
    score_predictions(Path(load_config().data_root), datetime.now(timezone.utc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
