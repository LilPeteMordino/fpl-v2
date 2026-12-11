"""The baseline every chip is measured against: the normal recommended transfers played
forward week by week to GW38 (same optimiser and frozen policy as engine.live.recommend),
free transfers banking, prices held at today's values."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from engine.opt.milp import TransferPolicy, best_transfers
from engine.sim.squad import roll_free_transfers


@dataclass
class Week:
    gw: int
    before: list          # squad at the deadline, before this week's transfers
    after: list           # squad after them (the team that plays)
    bank_before: int
    bank_after: int
    ft: int               # free transfers available this week
    outs: list
    ins: list
    hits: int             # number of -4s taken


def simulate_plan(cands: pd.DataFrame, X_long: pd.DataFrame, squad: list, bank: int, ft: int,
                  prices: dict, rules, policy: TransferPolicy, last_gw: int = 38) -> list[Week]:
    """cands: element, position, team, cost. X_long: element x gw from the next GW.
    A player with no price is sold at his listed cost, else 0; no projection = 0 xPts."""
    gws = [int(g) for g in X_long.columns if g <= last_gw]
    known = dict(zip(cands["element"], cands["cost"].astype(int)))
    price = lambda e: int(prices.get(e, known.get(e, 0)))
    idx = pd.Index(cands["element"]).union(pd.Index(squad))
    X = X_long.reindex(index=idx).fillna(0.0)
    c = cands.assign(cost=cands["element"].map(price))
    cur, weeks = list(squad), []
    for g in gws:
        hz = [h for h in gws if g <= h < g + max(1, policy.horizon)]
        sv = {e: price(e) for e in cur}
        plan = best_transfers(c, X[hz], dict(sv), sv, bank, ft, rules, policy)
        after = [e for e in cur if e not in plan.outs] + list(plan.ins)
        bank_after = bank + sum(sv[o] for o in plan.outs) - sum(price(i) for i in plan.ins)
        hits = max(0, len(plan.ins) - ft)
        weeks.append(Week(g, cur, after, bank, bank_after, ft, list(plan.outs),
                          list(plan.ins), hits))
        ft = roll_free_transfers(max(ft - len(plan.ins), 0), rules, g + 1)
        cur, bank = after, bank_after
    return weeks
