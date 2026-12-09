"""How fresh is the data? Used by the CLI now and the app banner later.

    python -m engine.freshness
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

from engine.store.snapshots import SnapshotRecord, latest_table, read_manifest
from engine.gameweeks import next_deadline_event, parse_time

MAX_AGE_H = 26
PRE_DEADLINE_ALERT_MIN = 60


def status(now: datetime, manifest: list[SnapshotRecord], events: list[dict]) -> dict:
    last = max(manifest, key=lambda r: r.time, default=None)
    nxt = next_deadline_event(now, events)
    age_h = (now - last.time).total_seconds() / 3600 if last else None
    pre_done = bool(nxt) and any(r.kind == "pre_deadline" and r.next_gw == nxt["id"]
                                 for r in manifest)
    mins_to_deadline = ((parse_time(nxt["deadline_time"]) - now).total_seconds() / 60
                        if nxt else None)
    reasons = []
    if last is None:
        reasons.append("no snapshots yet")
    elif age_h > MAX_AGE_H:
        reasons.append(f"last snapshot {age_h:.0f}h old")
    if mins_to_deadline is not None and mins_to_deadline < PRE_DEADLINE_ALERT_MIN and not pre_done:
        reasons.append(f"GW{nxt['id']} deadline in {mins_to_deadline:.0f} min, no pre-deadline snapshot")
    return {
        "last_ts": last.ts if last else None,
        "last_kind": last.kind if last else None,
        "age_hours": round(age_h, 1) if age_h is not None else None,
        "next_gw": nxt["id"] if nxt else None,
        "next_deadline": nxt["deadline_time"] if nxt else None,
        "minutes_to_deadline": round(mins_to_deadline) if mins_to_deadline is not None else None,
        "pre_deadline_done": pre_done,
        "stale": bool(reasons),
        "reasons": reasons,
    }


def main() -> int:
    from engine.config import load_config
    root = Path(load_config().data_root)
    events = latest_table(root, "events")
    ev = events.to_dict("records") if len(events) else []
    s = status(datetime.now(timezone.utc), read_manifest(root), ev)
    for k, v in s.items():
        print(f"{k:>20}: {v}")
    return 1 if s["stale"] else 0


if __name__ == "__main__":
    sys.exit(main())
