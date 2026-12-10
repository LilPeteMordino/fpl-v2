"""Take one snapshot.

    python -m jobs.refresh --kind daily|pre_deadline|post_gw [--gw N]
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from engine.config import Config, load_config
from engine.ingest import endpoints as ep
from engine.ingest.client import FplClient, FplHttpError
from engine.store import db
from engine.store.snapshots import format_ts, read_manifest, write_snapshot
from engine.store.tables import build_tables, current_event, season_label
from engine.gameweeks import next_deadline_event

KEEP_RAW = {"pre_deadline", "post_gw"}


def run(kind: str, now: datetime, client: FplClient, cfg: Config, gw: int | None = None,
        bootstrap: dict | None = None, fixtures: list | None = None, log=print):
    t0 = time.monotonic()
    root = Path(cfg.data_root)
    b = bootstrap if bootstrap is not None else ep.bootstrap(client)
    f = fixtures if fixtures is not None else ep.fixtures(client)
    cur = current_event(b)
    cur_gw = cur["id"] if cur else None
    target_gw = gw if gw is not None else cur_gw
    payloads: dict = {"bootstrap": b, "fixtures": f}

    if cfg.entry_id:
        payloads["entry"] = ep.entry(client, cfg.entry_id)
        payloads["history"] = ep.entry_history(client, cfg.entry_id)
        payloads["transfers"] = ep.entry_transfers(client, cfg.entry_id)
        if target_gw:
            try:
                payloads["picks"] = ep.entry_picks(client, cfg.entry_id, target_gw)
                payloads["picks_gw"] = target_gw
            except FplHttpError as exc:  # e.g. team didn't exist that GW
                log(f"  picks for GW{target_gw} unavailable: {exc}")

    if kind == "post_gw":
        if target_gw is None:
            raise ValueError("post_gw needs a gameweek")
        payloads["live"] = ep.event_live(client, target_gw)
        payloads["live_gw"] = target_gw
        backfill = not any(r.kind == "post_gw" for r in read_manifest(root))
        ids = [e["id"] for e in b["elements"]]
        log(f"  fetching element-summary for {len(ids)} players"
            f" ({'full-season backfill' if backfill else f'GW{target_gw} rows only'})")
        summaries = {}
        for i, pid in enumerate(ids, 1):
            s = ep.element_summary(client, pid)
            if not backfill:
                s = {**s, "history": [h for h in s["history"] if h["round"] == target_gw]}
            summaries[pid] = s
            if i % 200 == 0:
                log(f"    {i}/{len(ids)}")
        payloads["element_summaries"] = summaries

    tables = build_tables(payloads)
    raw = None
    if kind in KEEP_RAW:
        raw = {k: payloads[k] for k in
               ("bootstrap", "fixtures", "entry", "history", "transfers", "picks", "live")
               if k in payloads}
    nxt = next_deadline_event(now, b["events"])
    rec = write_snapshot(
        root, format_ts(now), kind, season_label(b), target_gw, raw, tables,
        meta={"next_gw": nxt["id"] if nxt else None,
              "next_deadline": nxt["deadline_time"] if nxt else None,
              "requests": client.request_count},
    )
    if "history" in payloads:
        conn = db.connect(root / "app.sqlite")
        db.upsert_my_results(conn, tables["my_gw_history"], tables["my_chips"],
                             rec.created_at)
        db.insert_my_transfers(conn, tables["my_transfers"])
        conn.close()
    log(f"  wrote {rec.ts}_{rec.kind}: {len(rec.tables)} tables, "
        f"{sum(rec.tables.values())} rows, {client.request_count} requests, "
        f"{time.monotonic() - t0:.0f}s")
    return rec


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--kind", required=True, choices=["daily", "pre_deadline", "post_gw"])
    ap.add_argument("--gw", type=int, default=None)
    ap.add_argument("--data-root", type=Path, default=None,
                    help="write somewhere other than data/ (for trial runs)")
    args = ap.parse_args(argv)
    cfg = load_config()
    if args.data_root:
        cfg = replace(cfg, data_root=args.data_root.resolve())
    now = datetime.now(timezone.utc)
    run(args.kind, now, FplClient(cfg), cfg, gw=args.gw)
    from jobs.tick import after_snapshot      # decision (+ predictions/scoring), never fatal
    after_snapshot(args.kind, Path(cfg.data_root), now)
    return 0


if __name__ == "__main__":
    sys.exit(main())
