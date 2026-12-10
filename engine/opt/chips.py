"""Chip timing: "play it in the best week".

Each GW, for every chip still available, estimate what it would add this week and in every
remaining week before it expires, and play it now if this week is the best. Nothing is tuned.

What each chip adds (projected points):
  3xc      the captain's xPts (the third multiple)
  bboost   the bench's xPts
  freehit  best one-week squad (same budget) minus the current team, for that week
  wildcard best rebuild over the transfer horizon minus the normal transfer plan; compared
           with doing the same next week (after this week's normal transfers)

Look-ahead (user decision, 2026-12-10): doubles and blanks are visible only LOOKAHEAD weeks
ahead. Weeks further out are valued per fixture (as if every team plays once), so a double
that FPL had not yet announced cannot pull a chip forward or hold it back.

When chips that expire together outnumber the weeks left, the most valuable one is played
now so none is wasted (one chip per GW).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from engine.opt.milp import TransferPolicy, _pool, pick_lineup, solve_squad
from engine.rules import SeasonRules
from engine.sim.chips import ChipState

LOOKAHEAD = 4


def lineup_value(picks, xcol: dict, positions: dict, captain_mult: int = 2,
                 bench_boost: bool = False) -> float:
    xi, bench, cap, _ = pick_lineup(list(picks), xcol, positions)
    v = sum(xcol.get(e, 0.0) for e in xi) + (captain_mult - 1) * xcol.get(cap, 0.0)
    if bench_boost:
        v += sum(xcol.get(e, 0.0) for e in bench)
    return float(v)


def squad_value(picks, X: pd.DataFrame, weights, positions: dict) -> float:
    return float(sum(w * lineup_value(picks, X.iloc[:, g].to_dict(), positions)
                     for g, w in enumerate(weights)))


def mask_far_doubles(X: pd.DataFrame, n_fix: pd.DataFrame, gw: int,
                     sight: int | None = LOOKAHEAD) -> pd.DataFrame:
    """Weeks beyond the look-ahead: per-fixture value (a blank counts as one average
    fixture from the visible window), so unannounced doubles/blanks are invisible.
    sight=None: full sight of the final fixture list (no masking)."""
    if sight is None:
        return X
    vis = [g for g in X.columns if g <= gw + sight]
    nf = n_fix.reindex(index=X.index, columns=X.columns).fillna(0)
    typical = (X[vis].sum(axis=1) / nf[vis].sum(axis=1).replace(0, np.nan)).fillna(0.0)
    out = X.copy()
    for g in X.columns:
        if g > gw + sight:
            per = X[g] / nf[g].replace(0, np.nan)
            out[g] = per.fillna(typical)
    return out


@dataclass
class Market:
    """What a rebuild can spend: candidates at current prices, owned players at sell value."""
    cands: pd.DataFrame          # element, position, team, cost
    picks: list
    sell_values: dict
    bank: int
    rules: SeasonRules
    positions: dict

    @property
    def budget(self) -> int:
        return self.bank + sum(self.sell_values.values())

    def _cands(self, score: pd.Series) -> pd.DataFrame:
        c = self.cands.copy()
        own = c["element"].isin(self.picks)
        c.loc[own, "cost"] = c.loc[own, "element"].map(self.sell_values)
        c["score"] = c["element"].map(score).fillna(0.0)
        return _pool(c, set(self.picks), 30)

    def rebuild(self, X: pd.DataFrame, weights) -> tuple[list, float]:
        """Unlimited free transfers (Wildcard/Free Hit)."""
        score = X.iloc[:, :len(weights)].mul(weights, axis=1).sum(axis=1)
        pool = self._cands(score)
        free = TransferPolicy(max_transfers=15, ft_gain=0.0, hit_margin=0.0)
        squad, _, _ = solve_squad(pool, X.iloc[:, :len(weights)], list(weights), self.rules,
                                  self.budget, None, 15, free)
        return squad, squad_value(squad, X, weights, self.positions)


@dataclass
class ChipCall:
    chip: str | None
    gains: dict = field(default_factory=dict)       # chip -> projected gain this week
    best_later: dict = field(default_factory=dict)  # chip -> best projected gain later
    squad: list | None = None                       # FH/WC squad


def _future_simple(chip, picks, Xc: pd.DataFrame, weeks, positions) -> float:
    best = -np.inf
    for g in weeks:
        xcol = Xc[g].to_dict()
        if chip == "3xc":
            _, _, cap, _ = pick_lineup(list(picks), xcol, positions)
            v = xcol.get(cap, 0.0)
        else:
            _, bench, _, _ = pick_lineup(list(picks), xcol, positions)
            v = sum(xcol.get(e, 0.0) for e in bench)
        best = max(best, v)
    return best


def decide(gw: int, chips: ChipState, last_gw: int, picks_after_transfers: list,
           market: Market, X_long: pd.DataFrame, n_fix: pd.DataFrame,
           wc_now: tuple[float, list] | None, wc_next: float | None,
           sight: int | None = LOOKAHEAD) -> ChipCall:
    """X_long: projections from gw to the latest expiry. wc_now: (gain, squad) of a
    Wildcard this week vs the normal plan; wc_next: the same estimated for next week."""
    pos = market.positions
    Xc = mask_far_doubles(X_long, n_fix, gw, sight)
    avail = chips.available(gw)
    gains, later, fh_squad = {}, {}, None
    for chip in avail:
        E = chips.expiry(chip, gw, last_gw)
        weeks_later = [g for g in Xc.columns if gw < g <= E]
        if chip in ("3xc", "bboost"):
            gains[chip] = _future_simple(chip, picks_after_transfers, Xc, [gw], pos)
            later[chip] = _future_simple(chip, picks_after_transfers, Xc, weeks_later, pos)
        elif chip == "freehit":
            def fh_gain(xcol: pd.Series):
                sq, val = market.rebuild(xcol.to_frame(), [1.0])
                return val - lineup_value(market.picks, xcol.to_dict(), pos), sq
            gains[chip], fh_squad = fh_gain(Xc[gw])
            # each later week valued on its own (far weeks with doubles/blanks masked);
            # averaging them would understate the best later week and play the chip early
            vals = [fh_gain(Xc[g])[0] for g in weeks_later]
            later[chip] = max(vals) if vals else -np.inf
        elif chip == "wildcard" and wc_now is not None:
            gains[chip] = wc_now[0]
            E_ok = E > gw
            later[chip] = wc_next if (E_ok and wc_next is not None) else -np.inf
    want = [c for c in gains if gains[c] > 0 and gains[c] >= later[c]]
    # crunch: chips expiring together that outnumber the weeks left
    by_exp: dict[int, list] = {}
    for c in gains:
        by_exp.setdefault(chips.expiry(c, gw, last_gw), []).append(c)
    for E, cs in by_exp.items():
        if len(cs) >= E - gw + 1:
            top = max(cs, key=lambda c: gains[c])
            if gains[top] > 0:
                want.append(top)
    if not want:
        return ChipCall(None, gains, later)
    chip = max(set(want), key=lambda c: gains[c])
    squad = fh_squad if chip == "freehit" else (wc_now[1] if chip == "wildcard" else None)
    return ChipCall(chip, gains, later, squad)
