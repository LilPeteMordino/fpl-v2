"""The chip plan: every held chip valued in every week of its window against the simulated
transfer plan, the wildcard and Free Hit planners, and the what-if table. Pure (no I/O);
jobs/chips.py writes the result.

Values (projected points the chip adds in that week):
  3xc       the captain's xPts, on the simulated squad after that week's transfers
  bboost    the bench's xPts, same squad
  freehit   best one-week 15 (same budget) minus your squad before that week's transfers
  wildcard  best 15 over the next `horizon` weeks minus the simulated plan (after that week's
            transfers, less its hits) over the same weeks
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

import pandas as pd

from engine.chips.baseline import Week, simulate_plan
from engine.chips.calendar import clashes, doubles_blanks, top_weeks, unscheduled
from engine.chips.windows import ApiChips, Window, windows
from engine.opt.chips import Market, decide, lineup_value, squad_value
from engine.opt.milp import TransferPolicy, pick_lineup
from engine.sim.chips import CHIPS

SCHEMA = 1
FAR = 5                      # weeks after the next GW that count as "near"
CHIP_NAMES = {"wildcard": "Wildcard", "freehit": "Free Hit", "bboost": "Bench Boost",
              "3xc": "Triple Captain"}
POS_NAME = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}


def _weights(n: int, decay: float) -> list[float]:
    return [decay ** k for k in range(n)]


def _captain(squad, xcol: dict, pos: dict) -> float:
    return float(xcol.get(pick_lineup(list(squad), xcol, pos)[2], 0.0))


def _bench(squad, xcol: dict, pos: dict) -> float:
    return float(sum(xcol.get(e, 0.0) for e in pick_lineup(list(squad), xcol, pos)[1]))


def chip_values(weeks: list[Week], X_long: pd.DataFrame, market_for: Callable[[Week], Market],
                held: list[Window], horizon: int, decay: float):
    """-> (values {chip: {gw: pts}}, wc_squads {gw: squad}, fh_squads {gw: squad})."""
    values: dict[str, dict[int, float]] = {w.chip: {} for w in held}
    wc_squads: dict[int, list] = {}
    fh_squads: dict[int, list] = {}
    gws = [int(g) for g in X_long.columns]
    for w in weeks:
        g = w.gw
        if g not in gws:
            continue
        idx = pd.Index(X_long.index).union(pd.Index(w.before)).union(pd.Index(w.after))
        X = X_long.reindex(index=idx).fillna(0.0)
        xcol = X[g].to_dict()
        for win in held:
            if not win.start <= g <= win.stop or g in values[win.chip]:
                continue
            c = win.chip
            if c == "3xc":
                v = _captain(w.after, xcol, market_for(w).positions)
            elif c == "bboost":
                v = _bench(w.after, xcol, market_for(w).positions)
            elif c == "freehit":
                m = market_for(w)
                sq, val = m.rebuild(X[[g]], [1.0])
                fh_squads[g] = sq
                v = val - lineup_value(w.before, xcol, m.positions)
            elif c == "wildcard":
                m = market_for(w)
                hz = [h for h in gws if g <= h < g + max(1, horizon)]
                wts = _weights(len(hz), decay)
                sq, val = m.rebuild(X[hz], wts)
                wc_squads[g] = sq
                normal = squad_value(w.after, X[hz], wts, m.positions) - w.hits * m.rules.hit_cost
                v = val - normal
            else:
                continue
            values[c][g] = round(float(v), 2)
    return values, wc_squads, fh_squads


def _best(vals: dict) -> list | None:
    ok = [(g, v) for g, v in vals.items() if v is not None]
    if not ok:
        return None
    g, v = max(ok, key=lambda gv: (gv[1], -gv[0]))
    return [int(g), round(float(v), 2)]


def whatif(values: dict, wc_squads: dict, X_long: pd.DataFrame, pos: dict,
           held: list[Window]) -> dict:
    """{chip: {gw: {value, others: {chip: {before: [gw, v], after: [gw, v] | None}}}}}.
    Playing chip c in week g blocks g for the others; after a wildcard, Bench Boost and Triple
    Captain in the next four weeks are valued on the wildcard squad."""
    out: dict = {}
    for c, vals in values.items():
        for g, v in vals.items():
            if v is None:
                continue
            others = {}
            for d, dvals in values.items():
                if d == c:
                    continue
                after = {h: x for h, x in dvals.items() if h != g}
                if c == "wildcard" and d in ("bboost", "3xc") and g in wc_squads:
                    for h in list(after):
                        if g < h <= g + 4 and h in X_long.columns:
                            xcol = X_long[h].reindex(wc_squads[g]).fillna(0.0).to_dict()
                            f = _bench if d == "bboost" else _captain
                            after[h] = round(f(wc_squads[g], xcol, pos), 2)
                others[d] = {"before": _best(dvals), "after": _best(after)}
            out.setdefault(c, {})[g] = {"value": round(float(v), 2), "others": others}
    return out


def _player(e: int, inp, short: dict, xpts: float) -> dict:
    p = inp.players.set_index("id").loc[e] if e in set(inp.players["id"]) else None
    return {"id": int(e), "name": str(p["web_name"]) if p is not None else f"#{e}",
            "pos": POS_NAME.get(int(p["element_type"]), "?") if p is not None else "?",
            "team": short.get(int(p["team"]), "?") if p is not None else "?",
            "price": int(inp.prices.get(e, 0)), "xpts": round(float(xpts), 2)}


def build_plan(inp, X_long: pd.DataFrame, fixtures: pd.DataFrame, teams: pd.DataFrame,
               my_chips: pd.DataFrame, chips: pd.DataFrame, policy: TransferPolicy,
               model_version: str, snapshot_ts: str, now: datetime) -> dict:
    t0 = time.time()
    gw = int(inp.gw)
    X_long = X_long.reindex(columns=[g for g in X_long.columns if gw <= g <= 38])
    gws = [int(g) for g in X_long.columns]
    short = dict(zip(teams["id"].astype(int), teams["short_name"]))
    wins = windows(chips, my_chips)
    held = []                       # each chip's earliest held window only: a chip held in
    for w in ApiChips(wins).held(gw):   # two sets is planned for the window that expires first
        if all(h.chip != w.chip for h in held):
            held.append(w)
    held_chips = sorted({w.chip for w in held}, key=CHIPS.index)
    weeks = simulate_plan(inp.cands, X_long, inp.squad, inp.bank, inp.ft, inp.prices,
                          inp.rules, policy)
    by_gw = {w.gw: w for w in weeks}

    def market_for(w: Week) -> Market:
        return Market(inp.cands, w.before, {e: int(inp.prices.get(e, 0)) for e in w.before},
                      w.bank_before, inp.rules, inp.pos)

    values, wc_sq, fh_sq = chip_values(weeks, X_long, market_for, held, policy.horizon,
                                       policy.decay)
    tops = {c: top_weeks(values.get(c, {})) for c in held_chips}
    best = {c: next((g for g, r in t.items() if r == 1), None) for c, t in tops.items()}
    clash = clashes(best)
    db = doubles_blanks(fixtures, teams, gws)
    X0 = X_long.fillna(0.0)
    week_rows = [{"gw": g, "far": g > gw + FAR, "doubles": db[g]["doubles"],
                  "blanks": db[g]["blanks"],
                  "values": {c: values.get(c, {}).get(g) for c in held_chips},
                  "top": {c: tops[c][g] for c in held_chips if g in tops[c]},
                  "clash": g in clash} for g in gws]

    wildcard = None
    if values.get("wildcard"):
        g = min(values["wildcard"])
        hz = [h for h in gws if g <= h < g + policy.horizon]
        sq = wc_sq[g]
        before = by_gw[g].before
        tot = lambda e: float(X0[hz].reindex([e]).fillna(0.0).sum(axis=1).iloc[0])
        nxt = values["wildcard"].get(g + 1)
        bb = []
        if "bboost" in values:
            for h in range(g + 1, g + 5):
                if h in values["bboost"] and h in X0.columns:
                    bb.append([h, round(_bench(sq, X0[h].reindex(sq).fillna(0.0).to_dict(),
                                               inp.pos), 2)])
        wildcard = {"gw": g, "gain": values["wildcard"][g], "gain_next": nxt,
                    "cost_of_waiting": None if nxt is None else round(values["wildcard"][g] - nxt, 2),
                    "ins": [_player(e, inp, short, tot(e)) for e in sq if e not in before],
                    "outs": [_player(e, inp, short, tot(e)) for e in before if e not in sq],
                    "squad": [_player(e, inp, short, tot(e)) for e in sq],
                    "bb_after": bb}

    freehit = []
    for g in sorted(tops.get("freehit", {}), key=lambda g: tops["freehit"][g]):
        sq = fh_sq[g]
        xcol = X0[g].reindex(sq).fillna(0.0).to_dict()
        xi, _, cap, _ = pick_lineup(sq, xcol, inp.pos)
        freehit.append({"gw": g, "gain": values["freehit"][g],
                        "squad": [_player(e, inp, short, xcol[e]) for e in sq],
                        "xi": [int(e) for e in xi], "captain": int(cap)})

    wi = whatif(values, wc_sq, X0, inp.pos, held)
    return {
        "schema": SCHEMA,
        "meta": {"season": inp.season, "gw": gw, "snapshot_ts": snapshot_ts,
                 "created_at": now.isoformat(timespec="seconds"), "model_version": model_version,
                 "run_seconds": round(time.time() - t0, 1), "unscheduled": unscheduled(fixtures),
                 "far_after": gw + FAR},
        "chips": [{"chip": w.chip, "name": CHIP_NAMES.get(w.chip, w.chip),
                   "window": [w.start, w.stop], "used_gw": w.used_gw} for w in wins],
        "weeks": week_rows,
        "wildcard": wildcard,
        "freehit": freehit,
        "whatif": {c: {str(g): v for g, v in d.items()} for c, d in wi.items()},
        "baseline": [{"gw": w.gw, "outs": [int(e) for e in w.outs],
                      "ins": [int(e) for e in w.ins], "hits": int(w.hits)} for w in weeks],
    }


# ------------------------------------------------------------------ this week's flag
FLAG_CHIPS = ("freehit", "bboost", "3xc")          # the wildcard is never flagged


@dataclass
class ChipFlag:
    chip: str | None
    gain: float | None
    best: dict = field(default_factory=dict)       # chip -> (gw, value) on your current squad


def chip_flag(inp, rec, X_long: pd.DataFrame, n_fix: pd.DataFrame, api: ApiChips) -> ChipFlag:
    """This week's call by the backtested rule (engine.opt.chips.decide), wildcard off, full
    fixture list; plus each held Free Hit / Bench Boost / Triple Captain's best week left,
    valued the same way (TC/BB on the squad after this week's transfers, FH vs your squad)."""
    gw = int(rec.gw)
    idx = pd.Index(X_long.index).union(pd.Index(inp.squad)).union(pd.Index(rec.squad))
    X = X_long.reindex(index=idx, columns=[g for g in X_long.columns if gw <= g <= 38]).fillna(0.0)
    nf = n_fix.reindex(index=idx, columns=X.columns).fillna(0)
    sv = {e: int(inp.prices.get(e, 0)) for e in inp.squad}
    market = Market(inp.cands, list(inp.squad), sv, inp.bank, inp.rules, inp.pos)
    call = decide(gw, api, 38, list(rec.squad), market, X, nf, None, None, sight=None)
    best = {}
    for w in api.held(gw):
        if w.chip not in FLAG_CHIPS or w.chip in best:
            continue
        vals = {}
        for g in [g for g in X.columns if max(gw, w.start) <= g <= w.stop]:
            xcol = X[g].to_dict()
            if w.chip == "3xc":
                vals[g] = _captain(rec.squad, xcol, inp.pos)
            elif w.chip == "bboost":
                vals[g] = _bench(rec.squad, xcol, inp.pos)
            else:
                vals[g] = market.rebuild(X[[g]], [1.0])[1] - lineup_value(inp.squad, xcol, inp.pos)
        b = _best(vals)
        if b:
            best[w.chip] = (b[0], b[1])
    chip = call.chip if call.chip in FLAG_CHIPS else None
    return ChipFlag(chip, round(float(call.gains[chip]), 2) if chip else None, best)
