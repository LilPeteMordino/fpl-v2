"""Season calendar maths: doubles and blanks per GW, each chip's top weeks, clashes. Pure."""
from __future__ import annotations

import pandas as pd


def _counts(fixtures: pd.DataFrame, gws) -> pd.DataFrame:
    """team x gw fixture counts for the given GWs (teams with no fixture absent)."""
    f = fixtures.dropna(subset=["event"])
    f = f[f["event"].astype(int).isin(list(gws))]
    long = pd.concat([f[["event", "team_h"]].rename(columns={"team_h": "team"}),
                      f[["event", "team_a"]].rename(columns={"team_a": "team"})])
    long = long.astype({"event": int, "team": int})
    return long.groupby(["team", "event"]).size().unstack(fill_value=0).reindex(
        columns=list(gws), fill_value=0)


def doubles_blanks(fixtures: pd.DataFrame, teams: pd.DataFrame, gws) -> dict[int, dict]:
    short = dict(zip(teams["id"].astype(int), teams["short_name"]))
    c = _counts(fixtures, gws).reindex(index=sorted(short), fill_value=0)
    out = {}
    for g in gws:
        col = c[g]
        out[int(g)] = {"doubles": sorted(short[t] for t in col.index[col >= 2]),
                       "blanks": sorted(short[t] for t in col.index[col == 0])}
    return out


def unscheduled(fixtures: pd.DataFrame) -> int:
    return int(fixtures["event"].isna().sum())


def element_fixture_counts(fixtures: pd.DataFrame, roster: pd.DataFrame, gws) -> pd.DataFrame:
    """element x gw fixture counts (the n_fix argument of engine.opt.chips.decide)."""
    c = _counts(fixtures, gws)
    t = roster.set_index("element")["team"].astype(int)
    out = c.reindex(index=t.values, fill_value=0)
    out.index = t.index
    return out.reindex(columns=list(gws), fill_value=0)


def top_weeks(values: dict, n: int = 3) -> dict[int, int]:
    ok = [(g, v) for g, v in values.items() if v is not None and v > 0]
    ok.sort(key=lambda gv: (-gv[1], gv[0]))
    return {g: i + 1 for i, (g, _) in enumerate(ok[:n])}


def clashes(best: dict[str, int]) -> set[int]:
    seen: dict[int, int] = {}
    for g in best.values():
        if g is not None:
            seen[g] = seen.get(g, 0) + 1
    return {g for g, k in seen.items() if k >= 2}
