"""Fixture ticker (Step 6): next GWs per team, rated with the engine's own team strength.

For a fixture, "attack" is the expected xG for the team (opponent's defence rating times
the home/away base; higher is easier) and "defend" the expected xG against (opponent's
attack rating likewise; lower is easier). Pure."""
from __future__ import annotations

import math

import pandas as pd


def band_of(values: list[float], v: float, higher_better: bool) -> int:
    """Quintile band of v among values: 1 = best, 5 = worst."""
    n = len(values)
    if n == 0:
        return 3
    better = sum(1 for x in values if (x > v if higher_better else x < v))
    return min(5, 1 + better * 5 // n)


def fixture_grid(fixtures: pd.DataFrame, teams: pd.DataFrame, att: dict, dfn: dict,
                 base: tuple[float, float], gws: list[int]) -> dict:
    base_h, base_a = base
    short = dict(zip(teams["id"].astype(int), teams["short_name"]))
    name = dict(zip(teams["id"].astype(int), teams["name"]))
    f = fixtures.dropna(subset=["event"])
    f = f[f["event"].astype(int).isin(list(gws))]
    games: dict[tuple[int, int], list] = {}
    for r in f[["event", "team_h", "team_a"]].itertuples(index=False):
        g, h, a = int(r.event), int(r.team_h), int(r.team_a)
        games.setdefault((h, g), []).append((a, True))
        games.setdefault((a, g), []).append((h, False))

    rows = []
    for t in sorted(short):
        cells, att_run, dfn_run = [], 0.0, 0.0
        for g in gws:
            opps = games.get((t, g), [])
            xg = [float(dfn.get(o, 1.0)) * (base_h if home else base_a) for o, home in opps]
            xga = [float(att.get(o, 1.0)) * (base_a if home else base_h) for o, home in opps]
            att_run += sum(xg)
            dfn_run += sum(math.exp(-v) for v in xga)
            cells.append({"gw": int(g),
                          "opps": [{"short": short.get(o, "?"), "home": home} for o, home in opps],
                          "att": max(xg) if xg else None, "dfn": min(xga) if xga else None,
                          "att_band": None, "dfn_band": None, "double": len(opps) > 1})
        rows.append({"id": t, "short": short[t], "name": name.get(t, short[t]), "cells": cells,
                     "att_run": att_run, "dfn_run": dfn_run})

    all_att = [c["att"] for r in rows for c in r["cells"] if c["att"] is not None]
    all_dfn = [c["dfn"] for r in rows for c in r["cells"] if c["dfn"] is not None]
    for r in rows:
        for c in r["cells"]:
            if c["att"] is not None:
                c["att_band"] = band_of(all_att, c["att"], True)
                c["dfn_band"] = band_of(all_dfn, c["dfn"], False)
    return {"gws": [int(g) for g in gws], "teams": rows}
