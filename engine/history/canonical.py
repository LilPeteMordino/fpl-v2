"""Canonical per player-fixture schema shared by archive seasons and our own snapshots."""
from __future__ import annotations

import pandas as pd

POSITIONS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}
POS_ALIASES = {"GKP": "GK", "GK": "GK", "DEF": "DEF", "MID": "MID", "FWD": "FWD"}
DROP_POSITIONS = {"AM"}  # 2024-25 Assistant Manager chip "players"

STAT_COLS = [
    "minutes", "starts", "total_points", "goals_scored", "assists", "clean_sheets",
    "goals_conceded", "own_goals", "penalties_saved", "penalties_missed", "yellow_cards",
    "red_cards", "saves", "bonus", "bps", "expected_goals", "expected_assists",
    "expected_goals_conceded", "defensive_contribution", "clearances_blocks_interceptions",
    "tackles", "recoveries",
]
CANONICAL = (["season", "gw", "fixture", "element", "code", "position", "team",
              "opponent_team", "was_home", "kickoff_time"] + STAT_COLS
             + ["value", "selected", "transfers_balance"])


def canonical_gws(gw: pd.DataFrame, fixtures: pd.DataFrame, players: pd.DataFrame,
                  season: str) -> pd.DataFrame:
    """gw: per player-fixture rows (archive merged_gw or API element-summary history).
    fixtures: fixture, gw, team_h, team_a. players: element, code, element_type."""
    df = gw.copy()
    if "GW" in df.columns:
        df["gw"] = df["GW"]
    elif "round" in df.columns:
        df["gw"] = df["round"]
    df = df.drop(columns=[c for c in ("gw_x",) if c in df.columns])
    fx = fixtures[["fixture", "gw", "team_h", "team_a"]].rename(columns={"gw": "fx_gw"})
    df = df.merge(fx, on="fixture", how="left")
    df["was_home"] = df["was_home"].astype(str).str.lower().isin(["true", "1"])
    # team at the time of the fixture (handles mid-season moves)
    df["team"] = df["team_h"].where(df["was_home"], df["team_a"]).astype("Int64")
    df["gw"] = df["fx_gw"].fillna(df["gw"]).astype(int)  # rearranged fixtures -> real GW
    meta = players[["element", "code", "element_type"]]
    df = df.merge(meta, on="element", how="left", suffixes=("", "_p"))
    if "position" in df.columns:
        df = df[~df["position"].isin(DROP_POSITIONS)]
        pos = df["position"].map(POS_ALIASES)
        df["position"] = pos.fillna(df["element_type"].map(POSITIONS))
    else:
        df["position"] = df["element_type"].map(POSITIONS)
    df["season"] = season
    for c in STAT_COLS + ["value", "selected", "transfers_balance"]:
        if c not in df.columns:
            df[c] = pd.NA
        df[c] = pd.to_numeric(df[c], errors="coerce")
    out = df[CANONICAL].copy()
    out = out[out["position"].isin(["GK", "DEF", "MID", "FWD"])]  # drops managers (AM)
    return out.sort_values(["gw", "fixture", "element"]).reset_index(drop=True)
