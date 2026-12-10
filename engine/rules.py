"""Per-season rules and the FPL scoring table."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

HOLDOUT_SEASON = "2026-27"

# FPL game_config.scoring (2026-27, read from the API). Used for projections in all seasons;
# DefCon only applies in the defcon regime.
SCORING = {
    "goals_scored": {"GK": 10, "DEF": 6, "MID": 5, "FWD": 4},
    "assists": 3,
    "clean_sheets": {"GK": 4, "DEF": 4, "MID": 1, "FWD": 0},
    "goals_conceded_per_2": {"GK": -1, "DEF": -1, "MID": 0, "FWD": 0},
    "long_play": 2, "short_play": 1,
    "saves_per_3": 1, "penalties_saved": 5, "penalties_missed": -2,
    "yellow_cards": -1, "red_cards": -3, "own_goals": -2,
    "defensive_contribution": {"GK": 0, "DEF": 2, "MID": 2, "FWD": 2},
}
DEFCON_THRESHOLD = {"DEF": 10, "MID": 12, "FWD": 12}


@dataclass(frozen=True)
class SeasonRules:
    season: str
    regime: str                      # "pre_defcon" | "defcon"
    max_free_transfers: int          # most FTs that can be banked
    defcon: bool
    two_chip_sets: bool
    budget: int = 1000               # 0.1m units
    squad_shape: dict = field(default_factory=lambda: {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3})
    max_per_club: int = 3
    hit_cost: int = 4
    first_half_last_gw: int = 19
    extra_ft_topups: dict = field(default_factory=dict)   # gw -> FTs topped up to
    # from 2024-25 a Wildcard/Free Hit keeps banked FTs as they were; before, reset to 1
    chips_keep_fts: bool = False


RULES = {
    "2022-23": SeasonRules("2022-23", "pre_defcon", 2, False, False),
    "2023-24": SeasonRules("2023-24", "pre_defcon", 2, False, False),
    "2024-25": SeasonRules("2024-25", "pre_defcon", 5, False, False, chips_keep_fts=True),
    # AFCON: free transfers reset to 5 for GW16 (premierleague.com/en/news/4461660)
    "2025-26": SeasonRules("2025-26", "defcon", 5, True, True, extra_ft_topups={16: 5},
                            chips_keep_fts=True),
    "2026-27": SeasonRules("2026-27", "defcon", 5, True, True, chips_keep_fts=True),
}


def rules_for(season: str) -> SeasonRules:
    return RULES[season]


def defcon_actions(position, cbi, tackles, recoveries):
    """DEF count CBIT (clearances+blocks+interceptions + tackles); MID/FWD add recoveries."""
    cbi, tackles, recoveries = (np.asarray(x, dtype=float) for x in (cbi, tackles, recoveries))
    position = np.asarray(position)
    return np.where(position == "DEF", cbi + tackles,
                    np.where(np.isin(position, ["MID", "FWD"]), cbi + tackles + recoveries, 0))


def defcon_points(position, cbi, tackles, recoveries):
    """2 points if the per-match threshold is reached (capped at 2), else 0. GK never."""
    position = np.asarray(position)
    actions = defcon_actions(position, cbi, tackles, recoveries)
    thresh = np.select([position == "DEF", np.isin(position, ["MID", "FWD"])], [10, 12], np.inf)
    return np.where(actions >= thresh, 2, 0)


def points_from_stats(df: pd.DataFrame, defcon: bool) -> pd.Series:
    """Rebuild FPL points for each player-fixture row from its raw stats."""
    pos = df["position"]
    m = df["minutes"].fillna(0)
    pts = np.where(m >= 60, SCORING["long_play"], np.where(m > 0, SCORING["short_play"], 0))
    pts = pts + df["goals_scored"] * pos.map(SCORING["goals_scored"])
    pts = pts + df["assists"] * SCORING["assists"]
    pts = pts + df["clean_sheets"] * pos.map(SCORING["clean_sheets"])
    pts = pts + (df["goals_conceded"] // 2) * pos.map(SCORING["goals_conceded_per_2"])
    pts = pts + (df["saves"] // 3) * SCORING["saves_per_3"]
    for k in ("penalties_saved", "penalties_missed", "yellow_cards", "red_cards", "own_goals"):
        pts = pts + df[k] * SCORING[k]
    pts = pts + df["bonus"]
    if defcon:
        pts = pts + defcon_points(pos, df["clearances_blocks_interceptions"].fillna(0),
                                  df["tackles"].fillna(0), df["recoveries"].fillna(0))
    return pd.Series(pts, index=df.index).astype(float)
