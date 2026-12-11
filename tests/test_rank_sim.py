import time

import numpy as np
import pandas as pd

from engine.rank.points import PointsTable, load_points_table
from engine.rank.sim import pick_protect_chase, simulate_rank

XI = list(range(1, 12))
POS = ["GK"] + ["DEF"] * 4 + ["MID"] * 4 + ["FWD"] * 2


def info(extra=()):
    rows = [(e, p, 4.0, False) for e, p in zip(XI, POS)] + list(extra)
    return pd.DataFrame(rows, columns=["element", "position", "xpts", "unavailable"])


def mirror_field(n, captain):
    rows = [(i, e, pos + 1, 2 if e == captain else 1) for i in range(n)
            for pos, e in enumerate(XI)]
    return pd.DataFrame(rows, columns=["idx", "element", "position", "multiplier"])


def run(field, caps, cands, inf=None, seed=0, n=2000, totals=None):
    return simulate_rank(XI, cands, 1000, field, caps, totals or {i: 1000 for i in caps},
                         inf if inf is not None else info(), load_points_table(), scale=1000.0,
                         n_draws=n, seed=seed)


def test_deterministic_with_seed():
    f = mirror_field(50, 9)
    caps = {i: 9 for i in range(50)}
    a, b = run(f, caps, [9, 10]), run(f, caps, [9, 10])
    pd.testing.assert_frame_equal(a, b)


def test_mirror_field_same_captain_is_zero():
    f = mirror_field(50, 9)
    s = run(f, {i: 9 for i in range(50)}, [9]).set_index("element")
    assert s.loc[9, "mean"] == 0 and s.loc[9, "p10"] == 0 and s.loc[9, "p90"] == 0


def test_uncaptained_pick_has_wider_range_than_template_captain():
    f = mirror_field(50, 9)
    s = run(f, {i: 9 for i in range(50)}, [9, 10]).set_index("element")
    assert (s.loc[10, "p90"] - s.loc[10, "p10"]) > (s.loc[9, "p90"] - s.loc[9, "p10"])


def test_unavailable_player_draws_zero():
    inf = info()
    inf.loc[inf["element"] == 10, "unavailable"] = True
    f = mirror_field(50, 9)
    s = run(f, {i: 9 for i in range(50)}, [9, 10], inf=inf).set_index("element")
    # captaining a non-player gains nothing and the field's captain points count against you
    assert s.loc[10, "mean"] <= 0 and s.loc[10, "p90"] <= 0


def test_speed_1000_managers_5000_draws():
    f = mirror_field(1000, 9)
    t = time.time()
    run(f, {i: 9 for i in range(1000)}, XI, n=5000)
    assert time.time() - t < 5


def test_pick_protect_chase_rules():
    sim = pd.DataFrame({"element": [1, 2, 3], "mean": [10.0, 30.0, -5.0],
                        "p10": [-50.0, -80.0, -200.0], "p90": [60.0, 140.0, 300.0]})
    r = pick_protect_chase(sim, {1: 6, 2: 5, 3: 4})
    assert r == {"protect": 1, "chase": 3, "recommended": "protect"}
    sim.loc[2, "mean"] = 40.0
    assert pick_protect_chase(sim, {1: 6, 2: 5, 3: 4})["recommended"] == "chase"


def test_no_chase_when_same_player():
    sim = pd.DataFrame({"element": [1, 2], "mean": [10.0, 0.0], "p10": [0.0, -10.0],
                        "p90": [90.0, 50.0]})
    assert pick_protect_chase(sim, {1: 6, 2: 5}) == {"protect": 1, "chase": None,
                                                     "recommended": "protect"}


def test_ties_go_to_higher_xpts():
    sim = pd.DataFrame({"element": [1, 2], "mean": [0.0, 0.0], "p10": [-10.0, -10.0],
                        "p90": [50.0, 50.0]})
    assert pick_protect_chase(sim, {1: 5, 2: 6})["protect"] == 2


def test_bench_boost_bench_not_counted_next_week():
    f = mirror_field(50, 9)
    bench = pd.DataFrame([(i, 20 + b, 12 + b, 1) for i in range(50) for b in range(4)],
                         columns=["idx", "element", "position", "multiplier"])
    inf = info([(20 + b, "MID", 6.0, False) for b in range(4)])
    s = run(pd.concat([f, bench]), {i: 9 for i in range(50)}, [9], inf=inf).set_index("element")
    assert s.loc[9, "mean"] == 0 and s.loc[9, "p10"] == 0
