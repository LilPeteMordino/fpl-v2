"""Hourly entry point for the scheduler: fetch events + fixtures, decide, run what's due.

    python -m jobs.tick            # normal
    python -m jobs.tick --dry-run  # only print what would run

Exit codes: 0 = ok or nothing due or FPL mid-update (retried next tick); 1 = failure.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from engine.config import load_config
from engine.ingest import endpoints as ep
from engine.ingest.client import FplClient, GameUpdating
from engine.store.snapshots import read_manifest
from jobs.refresh import run
from jobs.schedule import decide


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    cfg = load_config()
    client = FplClient(cfg)
    now = datetime.now(timezone.utc)
    try:
        b = ep.bootstrap(client)
        f = ep.fixtures(client)
        due = decide(now, b["events"], f, read_manifest(Path(cfg.data_root)))
        print(f"{now:%Y-%m-%d %H:%M}Z due: {due or 'nothing'}")
        if args.dry_run:
            return 0
        for kind, gw in due.items():
            run(kind, now, client, cfg, gw=gw, bootstrap=b, fixtures=f)
    except GameUpdating as exc:
        print(f"FPL is updating, will retry next tick: {exc}")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
