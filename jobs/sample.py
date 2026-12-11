"""Post-deadline ownership sample (Step 4).

    python -m jobs.sample      (run hourly by .github/workflows/sample.yml)

Once per gameweek, 20+ minutes after the deadline (picks are hidden until then), sample
1,000 managers within +-500k places of your overall rank and 1,000 from the top 10k, and
store their picks with no names or entry ids:

    <data_root>/ownership/<season>/gw<N>.parquet       picks (STORED_COLS)
    <data_root>/ownership/<season>/gw<N>_eo.parquet    owned / captain / EO per group
    <data_root>/ownership/<season>/gw<N>_meta.json     written last; marks the GW done

Nothing is written unless the whole run succeeds, so a failed or interrupted run is
simply redone next hour.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Mapping

import pandas as pd

from engine.config import load_config
from engine.gameweeks import parse_time
from engine.ingest import endpoints as ep
from engine.ingest.client import FplClient, FplHttpError, GameUpdating
from engine.rank.sample import (PER_PAGE, STORED_COLS, TOP_PAGES, band_pages, draw_pages,
                                eo_table, picks_rows)
from engine.store.snapshots import latest_table
from engine.store.tables import season_label

DUE_AFTER = timedelta(minutes=20)
PAGES_PER_GROUP = 20
MIN_SUCCESS = 0.8


def ownership_dir(root: Path, season: str) -> Path:
    return Path(root) / "ownership" / season


def sample_due(now: datetime, events: list[dict], root: Path, season: str) -> int | None:
    """The latest event whose deadline passed 20+ min ago, if it has no sample yet."""
    started = [e for e in events if parse_time(e["deadline_time"]) <= now]
    if not started:
        return None
    latest = max(started, key=lambda e: e["id"])
    if parse_time(latest["deadline_time"]) + DUE_AFTER > now:
        return None              # picks for the latest GW not reliably visible yet
    gw = latest["id"]
    if (ownership_dir(root, season) / f"gw{gw}_meta.json").exists():
        return None
    return gw


def captain_hit_rate(picks: pd.DataFrame, xpts: Mapping[int, float]) -> float | None:
    """Share of near-group managers whose captain is their highest-xPts starter."""
    if not xpts:
        return None
    near = picks[(picks["group"] == "near") & (picks["multiplier"] >= 1)]
    if near.empty:
        return None
    hits = 0
    n = 0
    for _, g in near.groupby("idx"):
        x = g["element"].map(lambda e: xpts.get(int(e), float("-inf")))
        best = g.assign(x=x).sort_values(["x", "element"], ascending=[False, True])
        cap = g.loc[g["multiplier"] >= 2, "element"]
        if cap.empty:
            continue
        n += 1
        hits += int(best["element"].iat[0] == cap.iat[0])
    return hits / n if n else None


def _xpts_for(root: Path, gw: int) -> dict[int, float]:
    path = Path(root) / "app.sqlite"
    if not path.exists():
        return {}
    conn = sqlite3.connect(path)
    try:
        rows = conn.execute(
            "SELECT element_id, projected_points FROM predictions_log WHERE gw=? AND "
            "record_type='player' ORDER BY id", (gw,)).fetchall()
    except sqlite3.Error:
        return {}
    finally:
        conn.close()
    return {int(e): float(x) for e, x in rows}     # later rows (newest run) win


def _sample_group(client, group: str, pages: list[int], gw: int, log) -> tuple[list, int, int]:
    rows, idx, skipped = [], 0, 0
    for page in pages:
        st = ep.league_standings(client, ep.OVERALL_LEAGUE, page)
        for r in st["standings"]["results"]:
            try:
                pk = ep.entry_picks(client, int(r["entry"]), gw)
            except GameUpdating:
                raise
            except FplHttpError:
                skipped += 1
                continue
            rows += picks_rows(group, idx, r["rank"], r["total"], pk)
            idx += 1
    return rows, idx, skipped


def _write(path: Path, writer) -> None:
    tmp = path.with_name(path.name + ".tmp")
    writer(tmp)
    os.replace(tmp, path)


def run_sample(root: Path, now: datetime, client, gw: int, season: str,
               my_rank: int | None, log=print) -> Path | None:
    start_year = int(season[:4])
    seed = start_year * 100 + gw
    bands = {"near": band_pages(my_rank), "top": TOP_PAGES}
    rows: list[dict] = []
    groups: dict[str, dict] = {}
    for k, (group, band) in enumerate(bands.items()):
        if band is None:
            groups[group] = {"n": 0, "skipped": "rank unknown"}
            log(f"  {group}: skipped (rank unknown)")
            continue
        lo, hi = band
        pages = draw_pages(lo, hi, PAGES_PER_GROUP, seed + k)
        got, n, skipped = _sample_group(client, group, pages, gw, log)
        attempted = n + skipped
        if attempted == 0 or n / attempted < MIN_SUCCESS:
            log(f"::warning::{group}: only {n} of {attempted} managers read; nothing written")
            return None
        lo_rank, hi_rank = (lo - 1) * PER_PAGE + 1, hi * PER_PAGE
        groups[group] = {"n": n, "skipped": skipped, "lo_rank": lo_rank, "hi_rank": hi_rank,
                         "band_managers": hi_rank - lo_rank + 1, "pages": len(pages)}
        rows += got
        log(f"  {group}: {n} managers from {len(pages)} pages (ranks {lo_rank:,}-{hi_rank:,}),"
            f" {skipped} skipped")
    picks = pd.DataFrame(rows, columns=list(STORED_COLS))
    d = ownership_dir(root, season)
    d.mkdir(parents=True, exist_ok=True)
    meta = {"gw": gw, "season": season, "taken_at": now.isoformat(timespec="seconds"),
            "my_rank": my_rank, "seed": seed, "groups": groups,
            "captain_hit_rate": captain_hit_rate(picks, _xpts_for(root, gw))}
    _write(d / f"gw{gw}.parquet", lambda p: picks.to_parquet(p, index=False))
    eo = eo_table(picks) if len(picks) else pd.DataFrame(
        columns=["group", "element", "owned", "captain", "eo"])
    _write(d / f"gw{gw}_eo.parquet", lambda p: eo.to_parquet(p, index=False))
    meta_path = d / f"gw{gw}_meta.json"
    _write(meta_path, lambda p: p.write_text(json.dumps(meta, indent=1), encoding="utf-8"))
    return meta_path


def my_overall_rank(root: Path) -> int | None:
    h = latest_table(root, "my_gw_history")
    if h.empty or "overall_rank" not in h:
        return None
    h = h.dropna(subset=["overall_rank"]).sort_values("event")
    return int(h["overall_rank"].iat[-1]) if len(h) else None


def main() -> int:
    cfg = load_config()
    root = Path(cfg.data_root)
    now = datetime.now(timezone.utc)
    try:
        client = FplClient(cfg)
        b = ep.bootstrap(client)
        season = season_label(b)
        gw = sample_due(now, b["events"], root, season)
        print(f"{now:%Y-%m-%d %H:%M}Z ownership sample due: {gw or 'nothing'}")
        if gw is None:
            return 0
        path = run_sample(root, now, client, gw, season, my_overall_rank(root))
        if path is None:
            return 1
        meta = json.loads(path.read_text(encoding="utf-8"))
        print(f"  GW{gw} sample written; captain model hit rate: {meta['captain_hit_rate']}")
    except GameUpdating as exc:
        print(f"FPL is updating, will retry next hour: {exc}")
        return 0
    try:
        from jobs.decide import write_decision
        write_decision(root, now)
    except Exception as exc:  # noqa: BLE001 - the sample is already safe
        print(f"::warning::decision after sample failed: {type(exc).__name__}: {exc}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
