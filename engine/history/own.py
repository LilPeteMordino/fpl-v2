"""Build the current season in canonical form from our own Step 1 snapshots."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from engine.history.canonical import canonical_gws
from engine.store.snapshots import latest_table, load_table


def _fixtures(table: pd.DataFrame) -> pd.DataFrame:
    return table.rename(columns={"id": "fixture", "event": "gw"})[
        ["fixture", "gw", "team_h", "team_a", "kickoff_time", "team_h_score", "team_a_score"]]


def known_fixtures(data_root: Path, season: str):
    """gw -> the fixture list as it stood before that week's deadline (the newest snapshot
    before it; the first snapshot for weeks before snapshots began). A replay that uses it
    gives the same answer for a past week however fixtures move later."""
    fx = load_table(data_root, "fixtures", season)
    by_ts = {ts: _fixtures(g) for ts, g in fx.groupby("snapshot_ts")}
    times = sorted(by_ts)
    ev = latest_table(data_root, "events")
    deadline = {int(i): pd.Timestamp(d).strftime("%Y%m%dT%H%MZ")
                for i, d in zip(ev["id"], ev["deadline_time"])}

    def at(gw: int) -> pd.DataFrame:
        seen = [t for t in times if t <= deadline.get(gw, times[-1])]
        return by_ts[seen[-1] if seen else times[0]]
    return at


def own_season(data_root: Path, season: str):
    hist = load_table(data_root, "element_history", season)
    if hist.empty:
        raise FileNotFoundError(f"no element_history snapshots for {season}")
    # one row per player-fixture, latest snapshot wins (late corrections to bonus etc.)
    hist = (hist.sort_values("snapshot_ts")
                .drop_duplicates(["element", "fixture"], keep="last")
                .drop(columns=["snapshot_ts"]))
    fx = _fixtures(latest_table(data_root, "fixtures"))
    players = latest_table(data_root, "players").rename(columns={"id": "element"})[
        ["element", "code", "element_type", "team", "web_name", "now_cost"]]
    gws = canonical_gws(hist, fx, players, season)
    return gws, fx, players
