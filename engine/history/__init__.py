"""Season data in canonical form: archive seasons from data/history, the current season
from our own snapshots."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import pandas as pd

from engine.rules import SeasonRules, rules_for

ARCHIVE_SEASONS = ["2022-23", "2023-24", "2024-25", "2025-26"]
OWN_SEASONS = ["2026-27"]


@dataclass(frozen=True)
class SeasonData:
    season: str
    gws: pd.DataFrame        # canonical per player-fixture rows
    fixtures: pd.DataFrame   # fixture, gw, team_h, team_a, kickoff_time, scores
    players: pd.DataFrame    # element, code, element_type, team, web_name, now_cost
    rules: SeasonRules

    @property
    def last_gw(self) -> int:
        return int(self.gws["gw"].max())


def previous_season(season: str) -> str:
    y = int(season[:4]) - 1
    return f"{y}-{(y + 1) % 100:02d}"


@lru_cache(maxsize=8)
def load_season(season: str, data_root: str | None = None) -> SeasonData:
    from engine.config import load_config
    root = Path(data_root) if data_root else Path(load_config().data_root)
    if season in OWN_SEASONS:
        from engine.history.own import own_season
        gws, fx, players = own_season(root, season)
    else:
        d = root / "history" / season
        gws = pd.read_parquet(d / "gws.parquet")
        fx = pd.read_parquet(d / "fixtures.parquet")
        players = pd.read_parquet(d / "players.parquet")
    return SeasonData(season, gws, fx, players, rules_for(season))
