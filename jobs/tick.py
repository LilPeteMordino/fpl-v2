"""Hourly entry point for the scheduler: fetch events + fixtures, decide, run what's due.

    python -m jobs.tick            # normal
    python -m jobs.tick --dry-run  # only print what would run

Exit codes: 0 = ok or nothing due or FPL mid-update (retried next tick); 1 = failure.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from engine.config import load_config
from engine.ingest import endpoints as ep
from engine.ingest.client import FplClient, GameUpdating
from engine.store.snapshots import read_manifest
from jobs.refresh import run
from jobs.schedule import decide


def after_snapshot(kind: str, root: Path, now: datetime) -> None:
    """Decision file and chip plan after every snapshot; predictions before a deadline, scoring after a
    gameweek. Each step is separate and never blocks a snapshot."""
    inp = rec = payload = None          # inputs are read once and shared by the steps
    try:
        import jobs.decide as decide
        cfg, pol, _ = decide.load_frozen()
        inp = decide.load_inputs(root, now)
        rec = decide.recommend(root, now, cfg, pol, inp=inp)
        path = decide.write_decision(root, now, rec, inp=inp)
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - logged, snapshot already safe
        print(f"::warning::decision after {kind} failed: {type(exc).__name__}: {exc}")
    try:
        import jobs.chips as chips
        chips.write_plan(root, now, inp=inp)
    except Exception as exc:  # noqa: BLE001 - the last plan stays; never blocks the rest
        print(f"::warning::chip plan failed: {type(exc).__name__}: {exc}")
    try:
        import jobs.board as board
        board.write_board(root, now, rec=rec, inp=inp)
    except Exception as exc:  # noqa: BLE001 - the last board stays; never blocks the rest
        print(f"::warning::board failed: {type(exc).__name__}: {exc}")
    try:
        if kind == "pre_deadline":
            from jobs.predict import write_predictions
            write_predictions(root, now, rec=rec, payload=payload)
        elif kind == "post_gw":
            from jobs.score import score_predictions
            score_predictions(root, now)
    except Exception as exc:  # noqa: BLE001 - logged, snapshot already safe
        print(f"::warning::{kind} follow-up failed: {type(exc).__name__}: {exc}")
    try:
        import jobs.track as track
        if kind == "post_gw" or track.track_due(root):      # due: first run, or a retry
            track.write_track(root, now)
    except Exception as exc:  # noqa: BLE001 - the last track record stays
        print(f"::warning::track record failed: {type(exc).__name__}: {exc}")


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
            after_snapshot(kind, Path(cfg.data_root), now)
    except GameUpdating as exc:
        print(f"FPL is updating, will retry next tick: {exc}")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
