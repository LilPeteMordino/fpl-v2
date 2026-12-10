"""Fill actual_points in predictions_log for finished gameweeks.

    python -m jobs.score      (also run by jobs.tick after each post_gw snapshot)
"""
from __future__ import annotations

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
    if not todo:
        return 0
    hist = load_table(root, "element_history")
    hist = hist.sort_values("snapshot_ts").drop_duplicates(["element", "fixture"], keep="last")
    n = 0
    stamp = now.isoformat(timespec="seconds")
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


def main() -> int:
    score_predictions(Path(load_config().data_root), datetime.now(timezone.utc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
