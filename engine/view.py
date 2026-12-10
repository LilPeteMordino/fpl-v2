"""HistoryView: everything the model may know at the GW-N deadline, and nothing else.

- past:      every canonical row with gw < N (results and all).
- roster(N): who is in the game at N with team, position and price. Taken from the
             player's GW-N row (id/team/position/value only, never results), else his last
             past row. Players who have never appeared and blank at N are absent.
- schedule:  fixtures (ids, GW, teams) for gw >= N, with no scores.
- prior:     the whole previous season (all in the past).

Model code receives only a HistoryView. The leak-guard test scrambles every result for
gw >= N and asserts projections do not change.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from engine.history import SeasonData

ROSTER_COLS = ["element", "code", "position", "team", "value"]


@dataclass
class HistoryView:
    season: str
    before_gw: int
    past: pd.DataFrame
    prior: pd.DataFrame | None
    _roster_now: pd.DataFrame
    _schedule: pd.DataFrame
    rules: object

    @classmethod
    def build(cls, data: SeasonData, before_gw: int, prior: SeasonData | None = None,
              roster: pd.DataFrame | None = None):
        """roster: live mode passes today's player list (id/team/position/price from the
        latest snapshot) because the GW-N rows don't exist yet."""
        g = data.gws
        past = g[g["gw"] < before_gw].copy()
        if roster is None:
            now = (g[g["gw"] == before_gw].sort_values("kickoff_time")
                    .drop_duplicates("element")[ROSTER_COLS])
            last = (past.sort_values(["gw", "kickoff_time"])
                        .drop_duplicates("element", keep="last")[ROSTER_COLS])
            roster = pd.concat([now, last[~last["element"].isin(now["element"])]],
                               ignore_index=True)
        else:
            roster = roster[ROSTER_COLS]
        sched = data.fixtures[data.fixtures["gw"] >= before_gw][
            ["fixture", "gw", "team_h", "team_a", "kickoff_time"]].copy()
        return cls(data.season, before_gw, past, prior.gws if prior is not None else None,
                   roster.reset_index(drop=True), sched.reset_index(drop=True), data.rules)

    def roster(self) -> pd.DataFrame:
        return self._roster_now.copy()

    def schedule(self, gws) -> pd.DataFrame:
        s = self._schedule
        return s[s["gw"].isin(list(gws))].copy()
