"""Report, once, a deadline that passed without a pre-deadline snapshot.

    python -m jobs.missed      (run by refresh.yml after every tick)

Writes <data_root>/missed/<season>_gw<N>.json, so later runs stay quiet, and passes the
gameweek to the workflow, which fails after committing: that is what gets emailed.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from engine.config import load_config
from engine.gameweeks import parse_time
from engine.store.snapshots import SnapshotRecord, latest_table, read_manifest


def missed_gw(now: datetime, events: list[dict], manifest: list[SnapshotRecord]) -> int | None:
    """The latest passed deadline's gameweek, if data was already being kept by then and no
    pre-deadline snapshot was taken for it."""
    past = [e for e in events if parse_time(e["deadline_time"]) <= now]
    if not past or not manifest:
        return None
    last = max(past, key=lambda e: parse_time(e["deadline_time"]))
    gw = int(last["id"])
    if min(r.time for r in manifest) >= parse_time(last["deadline_time"]):
        return None
    season = max(manifest, key=lambda r: r.time).season
    done = any(r.kind == "pre_deadline" and r.next_gw == gw and r.season == season
               for r in manifest)
    return None if done else gw


def report(root: Path, now: datetime, events: list[dict], manifest: list[SnapshotRecord]
           ) -> int | None:
    """missed_gw, the first time only."""
    gw = missed_gw(now, events, manifest)
    if gw is None:
        return None
    season = max(manifest, key=lambda r: r.time).season
    path = Path(root) / "missed" / f"{season}_gw{gw}.json"
    if path.exists():
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"gw": gw, "reported_at": now.isoformat(timespec="seconds")}),
                    encoding="utf-8")
    return gw


def main() -> int:
    root = Path(load_config().data_root)
    events = latest_table(root, "events")
    gw = report(root, datetime.now(timezone.utc),
                events.to_dict("records") if len(events) else [], read_manifest(root))
    print(f"missed pre-deadline snapshot: {f'GW{gw}' if gw else 'none to report'}")
    out = os.environ.get("GITHUB_OUTPUT")
    if gw and out:
        with open(out, "a", encoding="utf-8") as fh:
            fh.write(f"gw={gw}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
