"""Projection behaviour: doubles, blanks, availability, cold start, optimizer validity."""
from collections import Counter

import numpy as np
import pandas as pd
import pytest

from engine.history import SeasonData, load_season
from engine.model.config import ModelConfig
from engine.model.project import live_availability, project
from engine.opt.milp import TransferPolicy, best_initial_squad, best_transfers, pick_lineup
from engine.view import HistoryView


@pytest.fixture(scope="module")
def s25():
    return load_season("2025-26"), load_season("2024-25")


def with_fixtures(data: SeasonData, fixtures: pd.DataFrame) -> SeasonData:
    return SeasonData(data.season, data.gws, fixtures, data.players, data.rules)


def test_double_gameweek_sums_and_blank_is_zero(s25):
    data, prior = s25
    n = 12
    fx = data.fixtures.copy()
    gw_fx = fx[fx.gw == n]
    one, other = gw_fx.iloc[0], gw_fx.iloc[1]
    t_double = int(one.team_h)
    t_blank = int(other.team_h)          # its fixture (vs other.team_a) is removed
    # t_double gets a second GW-n fixture against other.team_a
    extra = one.copy()
    extra["fixture"], extra["team_a"] = 99999, int(other.team_a)
    fx2 = pd.concat([fx, extra.to_frame().T], ignore_index=True)
    fx2 = fx2[~((fx2.gw == n) & ((fx2.team_h == t_blank) | (fx2.team_a == t_blank)))]
    fx2[["gw", "team_h", "team_a", "fixture"]] = fx2[["gw", "team_h", "team_a", "fixture"]].astype(int)
    base = project(HistoryView.build(data, n, prior), [n]).set_index("element")
    mod = project(HistoryView.build(with_fixtures(data, fx2), n, prior), [n]).set_index("element")
    roster = HistoryView.build(data, n, prior).roster().set_index("element")
    dbl = roster.index[roster.team == t_double]
    blk = roster.index[roster.team == t_blank]
    assert (mod.loc[dbl, "n_fix"] == 2).all()
    starters = base.loc[dbl][base.loc[dbl, "xpts"] > 2].index
    assert (mod.loc[starters, "xpts"] > base.loc[starters, "xpts"] * 1.5).all()
    assert (mod.loc[blk, "xpts"] == 0).all() and (mod.loc[blk, "n_fix"] == 0).all()
    assert mod.loc[blk, "why"].str.contains("blank GW").all()


def test_proxy_flag_zeroes_player(s25):
    data, prior = s25
    n = 15
    v = HistoryView.build(data, n, prior)
    p = project(v, [n]).set_index("element")
    flagged = p[p["avail"] == 0]
    assert len(flagged) > 0
    assert (flagged["xpts"] == 0).all()
    assert flagged["why"].str.contains("0 min in last 2").all()
    off = project(v, [n], ModelConfig(availability="off")).set_index("element")
    assert (off.loc[flagged.index, "avail"] == 1).all()


def test_cold_start_uses_last_season(s25):
    data, prior = s25
    p = project(HistoryView.build(data, 1, prior), [1]).set_index("element")
    assert p["xpts"].max() > 4            # established stars still project well at GW1
    assert p["xpts"].notna().all()


def test_live_availability_factor():
    players = pd.DataFrame({"id": [1, 2, 3, 4], "status": ["a", "d", "i", "a"],
                            "chance_of_playing_next_round": [None, 75, 0, 100]})
    assert live_availability(players) == {1: 1.0, 2: 0.75, 3: 0.0, 4: 1.0}


def test_optimizer_squad_and_transfers_are_legal(s25):
    data, prior = s25
    v = HistoryView.build(data, 10, prior)
    r = v.roster().rename(columns={"value": "cost"})
    X = project(v, [10, 11, 12]).pivot(index="element", columns="gw", values="xpts")
    pol = TransferPolicy(horizon=3)
    squad = best_initial_squad(r, X, data.rules, pol)
    meta = r.set_index("element")
    assert len(squad) == 15
    assert Counter(meta.loc[squad, "position"]) == {"GK": 2, "DEF": 5, "MID": 5, "FWD": 3}
    assert Counter(meta.loc[squad, "team"]).most_common(1)[0][1] <= 3
    assert meta.loc[squad, "cost"].sum() <= 1000
    # transfers from a squad with no money in the bank stay within budget
    picks = {e: int(meta.loc[e, "cost"]) for e in squad}
    plan = best_transfers(r, X, picks, picks, 0, 1, data.rules, pol)
    new = [e for e in squad if e not in plan.outs] + plan.ins
    spent = meta.loc[plan.ins, "cost"].sum() - meta.loc[plan.outs, "cost"].sum()
    assert spent <= 0 and len(new) == 15
    assert plan.objective >= plan.baseline


def test_pick_lineup_formation():
    pos = {i: p for i, p in enumerate(["GK", "GK"] + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3)}
    x = {i: float(i) for i in pos}     # forwards best, then mids...
    xi, bench, cap, vice = pick_lineup(list(pos), x, pos)
    c = Counter(pos[e] for e in xi)
    assert c["GK"] == 1 and c["DEF"] >= 3 and c["MID"] >= 2 and c["FWD"] >= 1 and len(xi) == 11
    assert pos[bench[0]] == "GK" and cap == 14 and vice == 13


@pytest.fixture(scope="module")
def proj15(s25):
    data, prior = s25
    return project(HistoryView.build(data, 15, prior), [15, 16, 17])


def test_parts_sum_to_xpts(proj15):
    from engine.model.project import PARTS
    assert set(PARTS) <= set(proj15.columns)
    np.testing.assert_allclose(proj15[list(PARTS)].sum(axis=1), proj15["xpts"], atol=1e-9)


def test_parts_zero_for_blank(s25):
    from engine.model.project import PARTS
    data, prior = s25
    n = 15
    fx = data.fixtures
    t = int(fx[fx.gw == n].iloc[0].team_h)
    fx2 = fx[~((fx.gw == n) & ((fx.team_h == t) | (fx.team_a == t)))]
    out = project(HistoryView.build(with_fixtures(data, fx2), n, prior), [n])
    blank = out[out["n_fix"] == 0]
    assert len(blank) > 0 and (blank[list(PARTS)] == 0).all().all()


def test_xpts_unchanged(proj15):
    assert proj15["xpts"].sum() == pytest.approx(2524.942630733084, abs=1e-6)
