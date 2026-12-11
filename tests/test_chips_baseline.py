"""The baseline: the normal transfer plan simulated week by week to GW38."""
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from engine.chips.baseline import simulate_plan
from engine.opt.milp import TransferPolicy
from engine.rules import RULES
from engine.sim.squad import validate_squad

R = RULES["2025-26"]
POL = TransferPolicy(horizon=5, decay=0.85, ft_gain=2.0, hit_margin=2.0)
GWS = list(range(15, 39))
RISER = 100


def market():
    """A 15-man squad (xPts 5, price 50) and 45 others (xPts 2, price 45), 20 clubs.
    Player 100 (MID, not owned) jumps to 9 xPts from GW23."""
    shape = ["GK"] * 2 + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3
    rows = [{"element": i + 1, "position": p, "team": i // 3 + 1, "cost": 50}
            for i, p in enumerate(shape)]
    others = ["GK"] * 6 + ["DEF"] * 15 + ["MID"] * 15 + ["FWD"] * 9
    rows += [{"element": 50 + i, "position": p, "team": 6 + i % 14, "cost": 45}
             for i, p in enumerate(others)]
    rows[-1] = {"element": RISER, "position": "MID", "team": 20, "cost": 50}
    cands = pd.DataFrame(rows)
    X = pd.DataFrame(2.0, index=cands["element"], columns=GWS)
    X.loc[1:15, :] = 5.0
    X.loc[RISER, [g for g in GWS if g >= 23]] = 9.0
    squad = list(range(1, 16))
    pos = dict(zip(cands["element"], cands["position"]))
    team = dict(zip(cands["element"], cands["team"]))
    prices = dict(zip(cands["element"], cands["cost"]))
    return cands, X, squad, pos, team, prices


def test_baseline_banks_free_transfers():
    cands, X, squad, pos, team, prices = market()
    X.loc[RISER, :] = 2.0                         # nothing worth buying
    weeks = simulate_plan(cands, X.loc[:, 20:25], squad, 0, 1, prices, R, POL)  # past the GW16 top-up
    assert [w.ft for w in weeks] == [1, 2, 3, 4, 5, 5]
    assert all(not w.ins for w in weeks)


@pytest.mark.slow
def test_baseline_squads_stay_legal():
    cands, X, squad, pos, team, prices = market()
    for w in simulate_plan(cands, X, squad, 0, 1, prices, R, POL):
        validate_squad(w.after, pos, team, R)
        assert w.bank_after >= 0 and len(w.outs) == len(w.ins)


@pytest.mark.slow
def test_baseline_buys_the_riser():
    cands, X, squad, pos, team, prices = market()
    weeks = simulate_plan(cands, X, squad, 0, 1, prices, R, POL)
    bought = [w.gw for w in weeks if RISER in w.ins]
    assert bought and bought[0] <= 23
    assert all(RISER in w.after for w in weeks if w.gw >= 23)


@pytest.mark.slow
def test_baseline_survives_missing_price():
    cands, X, squad, pos, team, prices = market()
    del prices[3]
    X = X.drop(index=3)                           # no projection either
    weeks = simulate_plan(cands, X, squad, 0, 1, prices, R, POL)
    for w in weeks:
        validate_squad(w.after, pos, team, R)
        assert w.bank_after >= 0


DATA = Path(__file__).resolve().parent.parent / "data"


@pytest.mark.slow
@pytest.mark.skipif(not (DATA / "manifest.jsonl").exists(), reason="no snapshot data")
def test_first_week_matches_recommend():
    from backtest.frozen import load_frozen
    from engine.live import load_inputs, project_gws, recommend
    now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    cfg, pol, _ = load_frozen()
    rec = recommend(DATA, now, cfg, pol)
    inp = load_inputs(DATA, now)
    proj = project_gws(inp, cfg, list(range(inp.gw, 39)))
    X = proj.pivot(index="element", columns="gw", values="xpts")
    t = time.time()
    weeks = simulate_plan(inp.cands, X, inp.squad, inp.bank, inp.ft, inp.prices, inp.rules, pol)
    print(f"\nbaseline GW{inp.gw}-38: {time.time() - t:.1f}s, "
          f"transfers {sum(len(w.ins) for w in weeks)}, hits {sum(w.hits for w in weeks)}")
    assert sorted(weeks[0].outs) == sorted(rec.outs) and sorted(weeks[0].ins) == sorted(rec.ins)
    assert len(weeks) == 39 - inp.gw
