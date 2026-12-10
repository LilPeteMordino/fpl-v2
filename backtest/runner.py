"""Walk-forward simulation of one strategy over one season under real rules."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from engine.history import SeasonData, load_season, previous_season
from dataclasses import replace

from engine.opt.chips import Market, decide, squad_value
from engine.opt.milp import best_initial_squad, best_transfers, pick_lineup
from engine.rules import RULES
from engine.sim.chips import ChipState
from engine.sim.gameweek import score_gameweek
from engine.sim.squad import (apply_transfers, free_transfers_after_chip, initial_squad,
                              roll_free_transfers)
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


def _wildcard_gain(market: Market, X: pd.DataFrame, weights, plan_picks: list,
                   hit_pts: int) -> tuple[float, list]:
    """Projected value of a wildcard rebuild over the horizon minus the normal plan's."""
    wc_squad, wc_val = market.rebuild(X, weights)
    normal = squad_value(plan_picks, X, weights, market.positions) - hit_pts
    return wc_val - normal, wc_squad


def simulate(strategy: Strategy, season: str, initial: list | None = None,
             last_gw: int | None = None, progress=None) -> pd.DataFrame:
    data, prior = load_with_prior(season)
    rules = data.rules
    last = last_gw or data.last_gw
    H = max(1, strategy.policy.horizon)
    weights_all = [strategy.policy.decay ** g for g in range(H)]
    chips = ChipState(rules) if strategy.chips else None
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
        avail = chips.available(gw) if chips and squad is not None else []
        end = max([gw + H - 1] + [chips.expiry(c, gw) for c in avail]) if avail else gw + H - 1
        gws = [g for g in range(gw, end + 1) if g <= 38]
        X_long = projections(strategy, view, gws)
        X = X_long[[g for g in gws if g < gw + H]]
        cands = roster.rename(columns={"value": "cost"})[["element", "position", "team", "cost"]]
        hits, n_tx = 0, 0
        ft_before = squad.free_transfers if squad is not None else 0
        call = None
        chip_pts = np.nan
        all_prices = {**last_price, **prices}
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
            sv = squad.selling_value(all_prices)
            plan = best_transfers(cands, X, squad.picks, sv, squad.bank, squad.free_transfers,
                                  rules, strategy.policy)
            before = squad
            if plan.ins:
                squad, hits = apply_transfers(squad, plan.outs, plan.ins, all_prices, meta_pos,
                                              meta_team, rules)
                n_tx = len(plan.ins)
            if avail:
                market = Market(cands, list(before.picks), sv, before.bank, rules, meta_pos)
                weights = weights_all[:X.shape[1]]
                wc_now = wc_next = None
                if "wildcard" in avail and gw > 1:
                    wc_now = _wildcard_gain(market, X, weights, list(squad.picks), hits)
                    nxt = [g for g in X_long.columns if gw < g <= gw + H]
                    if chips.expiry("wildcard", gw) > gw and nxt:
                        Xn = X_long[nxt]
                        wn = weights_all[:len(nxt)]
                        ft_n = roll_free_transfers(squad.free_transfers, rules, gw + 1)
                        sv_n = squad.selling_value(all_prices)
                        plan_n = best_transfers(cands, Xn, squad.picks, sv_n, squad.bank, ft_n,
                                                rules, strategy.policy)
                        picks_n = [e for e in squad.picks if e not in plan_n.outs] + plan_n.ins
                        hits_n = max(0, len(plan_n.ins) - ft_n) * rules.hit_cost
                        m_n = Market(cands, list(squad.picks), sv_n, squad.bank, rules, meta_pos)
                        wc_next = _wildcard_gain(m_n, Xn, wn, picks_n, hits_n)[0]
                nf = fixture_counts(view, gws)
                call = decide(gw, chips, 38, list(squad.picks), market, X_long, nf,
                              wc_now, wc_next)
                if call.chip in ("wildcard", "freehit"):
                    target = call.squad
                    outs = [e for e in before.picks if e not in target]
                    ins = [e for e in target if e not in before.picks]
                    chip_squad, _ = apply_transfers(replace(before, free_transfers=15), outs,
                                                    ins, all_prices, meta_pos, meta_team, rules)
                    normal_squad = squad
                    squad = chip_squad if call.chip == "wildcard" else before
                    hits, n_tx = 0, len(ins)
                if call.chip:
                    chips.play(call.chip, gw)
        playing = chip_squad if call is not None and call.chip == "freehit" else squad
        xg = X[gw] if gw in X.columns else pd.Series(dtype=float)
        x_now = {e: float(xg.get(e, 0.0)) for e in playing.picks}
        xi, bench, cap, vice = pick_lineup(list(playing.picks), x_now, meta_pos)
        if strategy.captain_rule == "ppg":
            ppg = season_ppg(view)
            ranked = sorted(xi, key=lambda e: ppg.get(e, 0.0), reverse=True)
            cap, vice = ranked[0], ranked[1]
        pts, mins = _actuals(data, gw)
        chip = call.chip if call is not None else None
        res = score_gameweek(xi, bench, cap, vice, pts, mins, meta_pos,
                             captain_multiplier=3 if chip == "3xc" else 2,
                             bench_boost=chip == "bboost")
        if chip == "3xc":
            chip_pts = res.captain_points if res.captain is not None else 0
        elif chip == "bboost":
            chip_pts = sum(int(pts.get(e, 0)) for e in bench)
        elif chip == "freehit":
            xo = {e: float(xg.get(e, 0.0)) for e in normal_squad.picks}
            l2 = pick_lineup(list(normal_squad.picks), xo, meta_pos)
            alt = score_gameweek(*l2, pts, mins, meta_pos)
            chip_pts = res.points - (alt.points - (max(0, len(plan.ins) - ft_before)
                                                   * rules.hit_cost))
        rho, p20 = (np.nan, np.nan)
        if len(xg):
            nf1 = fixture_counts(view, [gw])[gw]
            rho, p20 = projection_metrics(xg, nf1.reindex(xg.index).fillna(0), pts)
        value = sum(squad.selling_value({**last_price}).values()) + squad.bank
        rows.append({
            "season": season, "strategy": strategy.name, "gw": gw,
            "points": res.points - hits, "gross": res.points, "hits": hits,
            "transfers": n_tx, "free_transfers": ft_before,
            "captain": cap, "captain_points": res.captain_points * (res.captain is not None),
            "chip": chip, "chip_gain_proj": (call.gains.get(chip) if chip else np.nan),
            "chip_points": chip_pts,
            "bank": squad.bank, "value": value, "spearman": rho, "p_at_20": p20,
            **{f"pts_{p}": res.by_position.get(p, 0) for p in ("GK", "DEF", "MID", "FWD")},
        })
        if chip in ("wildcard", "freehit"):
            squad.free_transfers = free_transfers_after_chip(ft_before, rules, gw + 1)
        else:
            squad.free_transfers = roll_free_transfers(squad.free_transfers, rules, gw + 1)
        if progress:
            progress(strategy.name, season, gw)
    out = pd.DataFrame(rows)
    out.attrs["initial"] = initial_elements
    return out
