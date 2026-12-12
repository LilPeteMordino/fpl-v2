"""Entry point for the scheduler: fetch events + fixtures, decide, run what's due. When
nothing is, but overrides.toml was edited since the pages were written, rework them.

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
from engine.gameweeks import parse_time
from engine.ingest import endpoints as ep
from engine.ingest.client import FplClient, GameUpdating
from engine.overrides import overrides_hash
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


def stale_pages(root: Path) -> list[str]:
    """The pages' files not made with today's overrides.toml. Compared on every tick, so an
    edit is still picked up if GitHub drops the run its push started."""
    now, out = overrides_hash(root), []
    for folder in ("decisions", "board", "chips"):
        try:
            doc = json.loads((Path(root) / folder / "latest.json").read_text(encoding="utf-8"))
            fresh = doc["meta"].get("overrides") == now
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            fresh = False
        if not fresh:
            out.append(folder)
    return out


def overrides_changed(root: Path) -> bool:
    return bool(stale_pages(root))


def rework(root: Path, now: datetime) -> None:
    """Everything when the advice is out of date; else only the page that is, so one that
    keeps failing doesn't rewrite the others on every tick."""
    stale = stale_pages(root)
    if "decisions" in stale:
        after_snapshot(rework_kind(root, now), root, now)
        return
    for folder in stale:
        try:
            if folder == "board":
                import jobs.board as board
                board.write_board(root, now)
            else:
                import jobs.chips as chips
                chips.write_plan(root, now)
        except Exception as exc:  # noqa: BLE001 - the last one stays; tried again next tick
            print(f"::warning::{folder} rework failed: {type(exc).__name__}: {exc}")


def rework_kind(root: Path, now: datetime) -> str:
    """Between the pre-deadline run and the deadline the reworked advice is logged as well,
    so the advice scored later is the advice shown."""
    last = read_manifest(root)[-1]
    if last.kind == "pre_deadline" and last.next_deadline and now < parse_time(last.next_deadline):
        return "pre_deadline"
    return "overrides"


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
        root = Path(cfg.data_root)
        edited = not due and bool(read_manifest(root)) and overrides_changed(root)
        if edited:
            print("overrides file changed: reworking the pages")
        if args.dry_run:
            return 0
        for kind, gw in due.items():
            run(kind, now, client, cfg, gw=gw, bootstrap=b, fixtures=f)
            after_snapshot(kind, root, now)
        if edited:
            rework(root, now)
    except GameUpdating as exc:
        print(f"FPL is updating, will retry next tick: {exc}")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
