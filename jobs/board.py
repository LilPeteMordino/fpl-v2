"""Write the board (Step 6): what the Fixtures, My Team, Explorer and player pages read.

    python -m jobs.board        (also run by jobs.tick after every snapshot)

File: <data_root>/board/latest.json (schema 1). Only the latest is kept: it is ~280 KB and
nothing reads old boards (the decision files keep the advice history).
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from backtest.frozen import load_frozen
from engine.config import load_config
from engine.history import load_season, previous_season
from engine.live import load_inputs, recommend
from engine.model.project import project, team_strength
from engine.overrides import overrides_hash
from engine.pages.fixtures import fixture_grid
from engine.pages.players import player_rows, results_gw
from engine.pages.team import my_team
from engine.store.snapshots import latest_table, player_history, read_manifest
from engine.view import HistoryView
from jobs.decide import _write
from jobs.predict import model_version

SCHEMA = 1
GRID_GWS = 6


def previous_players(root: Path, hist: pd.DataFrame, events: pd.DataFrame, gw: int
                     ) -> pd.DataFrame:
    """Price and ownership at the previous deadline: the last snapshot before it, else (weeks
    before snapshots began) that GW's history rows: value, and selected / the GW's
    ranked_count as a percentage (None if the count is unknown)."""
    recs = read_manifest(root)
    for r in reversed(recs):
        f = root / "tables" / "players" / r.season / f"{r.ts}_{r.kind}.parquet"
        if r.season == recs[-1].season and r.next_gw == gw - 1 and f.exists():
            return pd.read_parquet(f)[["id", "now_cost", "selected_by_percent"]]
    h = hist[hist["round"].astype(int) == gw - 1]
    if not len(h):
        return pd.DataFrame(columns=["id", "now_cost", "selected_by_percent"])
    ev = events.set_index("id")
    managers = float(ev.at[gw - 1, "ranked_count"]) if gw - 1 in ev.index else 0.0
    last = h.sort_values("kickoff_time").groupby("element").last()
    own = ((last["selected"] / managers * 100).round(1).astype(str) if managers
           else pd.Series(None, index=last.index, dtype=object))
    return pd.DataFrame({"id": last.index.astype(int), "now_cost": last["value"].astype(int),
                         "selected_by_percent": own})


def previous_x5(root: Path, inp, cfg) -> pd.Series:
    """Next-5 xPts the frozen model had at the previous deadline (walk-forward recompute,
    the model's own history-based availability)."""
    if inp.gw <= 1:
        return pd.Series(dtype=float)
    data = load_season(inp.season, str(root))
    prior = load_season(previous_season(inp.season))
    view = HistoryView.build(data, inp.gw - 1, prior, roster=inp.roster)
    gws = [g for g in range(inp.gw - 1, inp.gw + 4) if g <= 38]
    p = project(view, gws, cfg)
    return p.groupby("element")["xpts"].sum()


def make_board(root: Path, now: datetime, rec=None, inp=None) -> dict:
    t0 = time.perf_counter()
    root = Path(root)
    cfg, pol, h = load_frozen()
    inp = inp or load_inputs(root, now)
    rec = rec or recommend(root, now, cfg, pol, inp=inp)
    gw = inp.gw
    x_now = rec.projections[["element", "gw", "xpts", "xmins", "avail_note"]]
    t = {n: latest_table(root, n) for n in ("fixtures", "teams", "events")}
    hist = player_history(root, inp.season)
    prev = previous_players(root, hist, t["events"], gw)
    x5_prev = previous_x5(root, inp, cfg)
    rows = player_rows(inp.players, prev, hist, x_now, x5_prev, t["teams"], gw)
    att, dfn, base = team_strength(inp.view, cfg)
    gws = [g for g in range(gw, gw + GRID_GWS) if g <= 38]
    grid = fixture_grid(t["fixtures"], t["teams"], att, dfn, base, gws)
    eo = {}
    try:
        import engine.rank.layer as layer
        ctx = layer.rank_context(root, rec, now)
        eo = (ctx or {}).get("eo") or {}
    except Exception as exc:  # noqa: BLE001 - My Team still works without EO
        print(f"::warning::board EO failed: {type(exc).__name__}: {exc}")
    by_id = {r["id"]: r for r in rows}
    team = my_team(list(inp.squad), by_id, x_now, inp.pos, list(rec.outs), eo, grid,
                   list(inp.notes), gw)
    snap = read_manifest(root)[-1]
    return {"schema": SCHEMA,
            "meta": {"season": snap.season, "gw": int(gw),
                     "results_gw": results_gw(hist, gw), "snapshot_ts": snap.ts,
                     "created_at": now.isoformat(timespec="seconds"),
                     "model_version": model_version(h), "overrides": overrides_hash(root),
                     "run_seconds": round(time.perf_counter() - t0, 1)},
            "grid": json.loads(json.dumps(grid, default=float)), "players": rows, "team": team}


def write_board(root: Path, now: datetime, rec=None, log=print, inp=None) -> Path:
    root = Path(root)
    board = make_board(root, now, rec, inp)
    text = json.dumps(board, ensure_ascii=False, separators=(",", ":"))
    meta = board["meta"]
    path = root / "board" / "latest.json"
    _write(path, text)
    log(f"  GW{meta['gw']} board ({meta['run_seconds']}s, {len(board['players'])} players)"
        f" -> {path.name}")
    return path


def main() -> int:
    write_board(Path(load_config().data_root), datetime.now(timezone.utc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
