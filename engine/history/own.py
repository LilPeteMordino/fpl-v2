"""Build the current season in canonical form from our own Step 1 snapshots."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from engine.history.canonical import canonical_gws
from engine.store.snapshots import latest_table, load_table


def own_season(data_root: Path, season: str):
    hist = load_table(data_root, "element_history", season)
    if hist.empty:
        raise FileNotFoundError(f"no element_history snapshots for {season}")
    # one row per player-fixture, latest snapshot wins (late corrections to bonus etc.)
    hist = (hist.sort_values("snapshot_ts")
                .drop_duplicates(["element", "fixture"], keep="last")
                .drop(columns=["snapshot_ts"]))
    fx = latest_table(data_root, "fixtures").rename(columns={"id": "fixture", "event": "gw"})
    fx = fx[["fixture", "gw", "team_h", "team_a", "kickoff_time", "team_h_score",
             "team_a_score"]]
    players = latest_table(data_root, "players").rename(columns={"id": "element"})[
        ["element", "code", "element_type", "team", "web_name", "now_cost"]]
    gws = canonical_gws(hist, fx, players, season)
    return gws, fx, players
