"""Squad and transfer optimisation (scipy MILP / HiGHS) plus lineup selection.

The transfer problem picks a 15-man squad that maximises the decayed sum of projected
starting-XI points (captain counted twice) over a look-ahead, minus 4 per hit, minus a
`hit_margin` per hit and a `ft_gain` threshold per transfer (so marginal moves are banked).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import lil_matrix

from engine.rules import SeasonRules

POS = ("GK", "DEF", "MID", "FWD")
XI_MIN = {"GK": 1, "DEF": 3, "MID": 2, "FWD": 1}
XI_MAX = {"GK": 1, "DEF": 5, "MID": 5, "FWD": 3}


@dataclass(frozen=True)
class TransferPolicy:
    horizon: int = 3
    decay: float = 0.85
    hit_margin: float = 2.0     # extra projected points a hit must clear beyond its 4
    ft_gain: float = 0.5        # min projected gain to spend a free transfer
    max_transfers: int = 3      # per GW
    allow_hits: bool = True
    pool_per_pos: int = 30


@dataclass
class TransferPlan:
    outs: list
    ins: list
    hits: int
    objective: float
    baseline: float             # objective with no transfers ("do nothing")


def _pool(cands: pd.DataFrame, keep: set, per_pos: int) -> pd.DataFrame:
    """Shrink the candidate set: current squad + best by score + best by value per pos."""
    parts = [cands[cands["element"].isin(keep)]]
    for p in POS:
        c = cands[cands["position"] == p]
        parts.append(c.nlargest(per_pos, "score"))
        parts.append(c.assign(v=c["score"] / c["cost"].clip(lower=35)).nlargest(8, "v")
                     .drop(columns="v"))
        parts.append(c.nsmallest(3, "cost"))
    return pd.concat(parts).drop_duplicates("element").reset_index(drop=True)


def solve_squad(cands: pd.DataFrame, xpts: pd.DataFrame, weights: list[float],
                rules: SeasonRules, budget: int, current: set | None = None,
                free_transfers: int = 15, policy: TransferPolicy | None = None,
                time_limit: float = 20.0) -> tuple[list[int], float, int]:
    """cands: element, position, team, cost (sell price for owned players).
    xpts: element x gw matrix (columns in GW order) aligned to weights.
    Returns (squad elements, objective, number of transfers)."""
    policy = policy or TransferPolicy()
    current = current or set()
    n, G = len(cands), len(weights)
    X = xpts.reindex(cands["element"]).fillna(0.0).to_numpy()[:, :G]
    # variable layout: x[n], l[n*G], c[n*G], h
    nv = n + 2 * n * G + 1
    ix = lambda i: i
    il = lambda i, g: n + g * n + i
    ic = lambda i, g: n + n * G + g * n + i
    ih = nv - 1
    obj = np.zeros(nv)
    for g, w in enumerate(weights):
        for i in range(n):
            obj[il(i, g)] = -w * X[i, g]
            obj[ic(i, g)] = -w * X[i, g]
    is_new = np.array([e not in current for e in cands["element"]], dtype=float)
    if current:
        obj[:n] += policy.ft_gain * is_new
        obj[ih] = rules.hit_cost + policy.hit_margin
    rows, lo, hi = [], [], []
    A = lil_matrix((0, nv))

    def add(coefs: dict, lb, ub):
        rows.append(coefs)
        lo.append(lb)
        hi.append(ub)

    pos = cands["position"].to_numpy()
    team = cands["team"].to_numpy()
    cost = cands["cost"].to_numpy()
    for p in POS:
        add({ix(i): 1 for i in range(n) if pos[i] == p}, rules.squad_shape[p],
            rules.squad_shape[p])
    owned_team = [team[i] for i in range(n) if cands["element"].iat[i] in current]
    for t in np.unique(team):
        # a mid-season move can leave you over the limit: you may keep, not add
        cap = max(rules.max_per_club, owned_team.count(t))
        add({ix(i): 1 for i in range(n) if team[i] == t}, 0, cap)
    add({ix(i): cost[i] for i in range(n)}, 0, budget)
    if current:
        new_idx = [i for i in range(n) if is_new[i]]
        add({ix(i): 1 for i in new_idx}, 0, policy.max_transfers)
        # h >= transfers - free_transfers
        c = {ix(i): 1 for i in new_idx}
        c[ih] = -1
        add(c, -np.inf, free_transfers)
        if not policy.allow_hits:
            add({ih: 1}, 0, 0)
    for g in range(G):
        add({il(i, g): 1 for i in range(n)}, 11, 11)
        add({ic(i, g): 1 for i in range(n)}, 1, 1)
        for p in POS:
            add({il(i, g): 1 for i in range(n) if pos[i] == p}, XI_MIN[p], XI_MAX[p])
        for i in range(n):
            add({il(i, g): 1, ix(i): -1}, -np.inf, 0)
            add({ic(i, g): 1, il(i, g): -1}, -np.inf, 0)
    A = lil_matrix((len(rows), nv))
    for r, coefs in enumerate(rows):
        for j, v in coefs.items():
            A[r, j] = v
    integrality = np.ones(nv)
    ub = np.ones(nv)
    ub[ih] = 15
    res = milp(obj, constraints=LinearConstraint(A.tocsr(), lo, hi), integrality=integrality,
               bounds=Bounds(np.zeros(nv), ub), options={"time_limit": time_limit})
    if res.x is None:
        raise RuntimeError(f"MILP failed: {res.message}")
    x = np.round(res.x).astype(int)
    chosen = cands["element"].to_numpy()[x[:n] == 1].tolist()
    n_tx = int(sum(1 for e in chosen if e not in current)) if current else 0
    return chosen, float(-res.fun), n_tx


def best_transfers(cands: pd.DataFrame, xpts: pd.DataFrame, squad_picks: dict,
                   sell_values: dict, bank: int, free_transfers: int, rules: SeasonRules,
                   policy: TransferPolicy) -> TransferPlan:
    """cands must include every currently owned player (with cost = sell value)."""
    current = set(squad_picks)
    weights = [policy.decay ** g for g in range(min(policy.horizon, xpts.shape[1]))]
    c = cands.copy()
    c.loc[c["element"].isin(current), "cost"] = c["element"].map(sell_values)
    budget = bank + sum(sell_values.values())
    score = xpts.iloc[:, :len(weights)].mul(weights, axis=1).sum(axis=1)
    c["score"] = c["element"].map(score).fillna(0.0)
    pool = _pool(c, current, policy.pool_per_pos)
    no_move = TransferPolicy(**{**policy.__dict__, "max_transfers": 0})
    _, base_obj, _ = solve_squad(pool, xpts, weights, rules, budget, current, free_transfers,
                                 no_move)
    if policy.max_transfers == 0:
        return TransferPlan([], [], 0, base_obj, base_obj)
    chosen, obj, n_tx = solve_squad(pool, xpts, weights, rules, budget, current,
                                    free_transfers, policy)
    if obj <= base_obj + 1e-6:
        return TransferPlan([], [], 0, base_obj, base_obj)
    outs = [e for e in current if e not in chosen]
    ins = [e for e in chosen if e not in current]
    hits = max(0, len(ins) - free_transfers)
    return TransferPlan(outs, ins, hits, obj, base_obj)


def best_initial_squad(cands: pd.DataFrame, xpts: pd.DataFrame, rules: SeasonRules,
                       policy: TransferPolicy) -> list[int]:
    weights = [policy.decay ** g for g in range(min(policy.horizon, xpts.shape[1]))]
    c = cands.copy()
    score = xpts.iloc[:, :len(weights)].mul(weights, axis=1).sum(axis=1)
    c["score"] = c["element"].map(score).fillna(0.0)
    pool = _pool(c, set(), policy.pool_per_pos + 10)
    chosen, _, _ = solve_squad(pool, xpts, weights, rules, rules.budget, None, 15, policy)
    return chosen


def pick_lineup(squad, xpts: dict, positions: dict, tiebreak: dict | None = None):
    """Best XI for one GW (greedy is optimal for FPL formation limits), bench ordered by
    xPts with the reserve GK first, captain/vice = top two in the XI."""
    tiebreak = tiebreak or {}
    key = lambda e: (xpts.get(e, 0.0), tiebreak.get(e, 0.0))
    by = {p: sorted([e for e in squad if positions[e] == p], key=key, reverse=True) for p in POS}
    xi = [by["GK"][0]] + by["DEF"][:3] + by["MID"][:2] + by["FWD"][:1]
    rest = by["DEF"][3:] + by["MID"][2:] + by["FWD"][1:]
    rest.sort(key=key, reverse=True)
    xi += rest[:4]
    bench = [by["GK"][1]] + sorted(rest[4:], key=key, reverse=True)
    ranked = sorted(xi, key=key, reverse=True)
    return xi, bench, ranked[0], ranked[1]
