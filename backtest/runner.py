"""Walk-forward simulation of one strategy over one season under real rules."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from engine.history import SeasonData, load_season, previous_season
from engine.opt.milp import best_initial_squad, best_transfers, pick_lineup
from engine.rules import RULES
from engine.sim.gameweek import score_gameweek
from engine.sim.squad import apply_transfers, initial_squad, roll_free_transfers
from engine.view import HistoryView
from backtest.strategies import Strategy, fixture_counts, projections, season_ppg


def load_with_prior(season: str) -> tuple[SeasonData, SeasonData | None]:
    data = load_season(season)
    prev = previous_season(season)
    prior = load_season(prev) if prev in RULES else None
    return data, prior


def _actuals(data: SeasonData, gw: int):
    g = data.gws[data.gws["gw"] == gw].groupby("element")
    return g["total_points"].sum().to_dict(), g["minutes"].sum().to_dict()


def projection_metrics(X: pd.Series, n_fix: pd.Series, actual: dict) -> tuple[float, float]:
    """Spearman over players with a fixture; precision@20 of top-20 projected vs actual."""
    mask = n_fix > 0
    x = X[mask]
    a = pd.Series(actual).reindex(x.index).fillna(0)
    if len(x) < 30:
        return np.nan, np.nan
    rho = spearmanr(x, a).statistic
    top_p = set(x.nlargest(20).index)
    top_a = set(a.nlargest(20).index)
    return float(rho), len(top_p & top_a) / 20


def simulate(strategy: Strategy, season: str, initial: list | None = None,
             last_gw: int | None = None, progress=None) -> pd.DataFrame:
    data, prior = load_with_prior(season)
    rules = data.rules
    last = last_gw or data.last_gw
    H = max(1, strategy.policy.horizon)
    squad = None
    last_price: dict[int, int] = {}
    meta_pos: dict[int, str] = {}
    meta_team: dict[int, int] = {}
    rows = []
    for gw in range(1, last + 1):
        view = HistoryView.build(data, gw, prior)
        roster = view.roster()
        prices = dict(zip(roster["element"], roster["value"].astype(int)))
        last_price.update(prices)
        meta_pos.update(zip(roster["element"], roster["position"]))
        meta_team.update(zip(roster["element"], roster["team"]))
        gws = [g for g in range(gw, gw + H) if g <= 38]
        X = projections(strategy, view, gws)
        cands = roster.rename(columns={"value": "cost"})[["element", "position", "team", "cost"]]
        hits, n_tx = 0, 0
        ft_before = squad.free_transfers if squad is not None else 0
        if squad is None:
            elements = initial or best_initial_squad(cands, X, rules, strategy.policy)
            squad = initial_squad(elements, prices, meta_pos, meta_team, rules)
            squad.free_transfers = 0
            initial_elements = elements
        else:
            owned_missing = [e for e in squad.picks if e not in prices]
            if owned_missing:  # left the league: keep at last known price, projects 0
                extra = pd.DataFrame({"element": owned_missing,
                                      "position": [meta_pos[e] for e in owned_missing],
                                      "team": [meta_team[e] for e in owned_missing],
                                      "cost": [last_price[e] for e in owned_missing]})
                cands = pd.concat([cands, extra], ignore_index=True)
            all_prices = {**last_price, **prices}
            plan = best_transfers(cands, X, squad.picks, squad.selling_value(all_prices),
                                  squad.bank, squad.free_transfers, rules, strategy.policy)
            if plan.ins:
                squad, hits = apply_transfers(squad, plan.outs, plan.ins, all_prices, meta_pos,
                                              meta_team, rules)
                n_tx = len(plan.ins)
        xg = X[gw] if gw in X.columns else pd.Series(dtype=float)
        x_now = {e: float(xg.get(e, 0.0)) for e in squad.picks}
        xi, bench, cap, vice = pick_lineup(list(squad.picks), x_now, meta_pos)
        if strategy.captain_rule == "ppg":
            ppg = season_ppg(view)
            ranked = sorted(xi, key=lambda e: ppg.get(e, 0.0), reverse=True)
            cap, vice = ranked[0], ranked[1]
        pts, mins = _actuals(data, gw)
        res = score_gameweek(xi, bench, cap, vice, pts, mins, meta_pos)
        rho, p20 = (np.nan, np.nan)
        if len(xg):
            nf = fixture_counts(view, [gw])[gw]
            rho, p20 = projection_metrics(xg, nf.reindex(xg.index).fillna(0), pts)
        value = sum(squad.selling_value({**last_price}).values()) + squad.bank
        rows.append({
            "season": season, "strategy": strategy.name, "gw": gw,
            "points": res.points - hits, "gross": res.points, "hits": hits,
            "transfers": n_tx, "free_transfers": ft_before,
            "captain": cap, "captain_points": res.captain_points * (res.captain is not None),
            "bank": squad.bank, "value": value, "spearman": rho, "p_at_20": p20,
            **{f"pts_{p}": res.by_position.get(p, 0) for p in ("GK", "DEF", "MID", "FWD")},
        })
        squad.free_transfers = roll_free_transfers(squad.free_transfers, rules, gw + 1)
        if progress:
            progress(strategy.name, season, gw)
    out = pd.DataFrame(rows)
    out.attrs["initial"] = initial_elements
    return out
