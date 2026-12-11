"""Differential finder (Step 4): low-EO players with secure minutes and good fixtures
that you could actually buy with one transfer."""
from __future__ import annotations

from typing import Mapping

import pandas as pd

from engine.rank.points import PointsTable

POS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}
EO_MAX = 0.10
XMINS_MIN = 75
MAX_PER_CLUB = 3


def variance_band(haul_pct: float) -> str:
    return "Low" if haul_pct < 8 else "Medium" if haul_pct <= 15 else "High"


def find_differentials(proj: pd.DataFrame, players: pd.DataFrame, squad: list[int], bank: int,
                       eo_near: Mapping[int, float], table: PointsTable, gw: int,
                       k: int = 5) -> list[dict]:
    """eo_near: 0-1 shares. Sell value proxy: the owned player's current price."""
    p = proj.drop_duplicates(["element", "gw"])
    total = p.groupby("element")["xpts"].sum()
    now = p[p["gw"] == gw].set_index("element")
    pl = players.drop_duplicates("id").set_index("id")
    horizon = p["gw"].nunique()
    club = pl.loc[[e for e in squad if e in pl.index], "team"].value_counts()
    worst = {}
    for e in squad:
        if e not in pl.index:
            continue
        pos = int(pl.at[e, "element_type"])
        if pos not in worst or total.get(e, 0.0) < total.get(worst[pos], 0.0):
            worst[pos] = e
    out = []
    for e, r in pl.iterrows():
        e = int(e)
        if e in squad or e not in now.index or e not in eo_near:
            continue
        if eo_near[e] >= EO_MAX or float(now.at[e, "xmins"]) < XMINS_MIN:
            continue
        pos = int(r["element_type"])
        sell = worst.get(pos)
        if sell is None or int(r["now_cost"]) > bank + int(pl.at[sell, "now_cost"]):
            continue
        n_club = int(club.get(r["team"], 0)) - int(pl.at[sell, "team"] == r["team"])
        if n_club >= MAX_PER_CLUB:
            continue
        haul = round(100 * table.haul_prob(POS[pos], float(now.at[e, "xpts"])), 1)
        x5, s5 = float(total.get(e, 0.0)), float(total.get(sell, 0.0))
        out.append({"id": e, "name": r["web_name"], "pos": POS[pos], "team": int(r["team"]),
                    "price": int(r["now_cost"]), "eo_near": round(100 * eo_near[e], 1),
                    "xpts5": round(x5, 1), "xpts": round(float(now.at[e, "xpts"]), 2),
                    "xmins": round(float(now.at[e, "xmins"]), 1),
                    "haul_pct": haul, "variance": variance_band(haul),
                    "replaces": pl.at[sell, "web_name"], "replaces_id": int(sell),
                    "why": f"{x5:.1f} pts over the next {horizon} GWs vs "
                           f"{pl.at[sell, 'web_name']} {s5:.1f}"})
    out.sort(key=lambda d: (-d["xpts5"], d["id"]))
    return out[:k]
