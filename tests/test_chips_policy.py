import gzip
import json

import pandas as pd

from backtest.manager import chip_weeks, load_manager, manager_table
from engine.opt.chips import LOOKAHEAD, Market, decide, lineup_value, mask_far_doubles
from engine.rules import RULES
from engine.sim.chips import ChipState
from engine.sim.squad import free_transfers_after_chip

R23, R24, R25 = RULES["2023-24"], RULES["2024-25"], RULES["2025-26"]


# ---------------------------------------------------------------- rules
def test_expiry_two_sets_and_old_rules():
    assert ChipState(R25).expiry("3xc", 5) == 19
    assert ChipState(R25).expiry("3xc", 25) == 38
    assert ChipState(R23).expiry("3xc", 5) == 38          # once per season before 2025-26
    assert ChipState(R23).expiry("wildcard", 5) == 19      # wildcards were always per half


def test_free_transfers_after_wildcard_or_free_hit():
    assert free_transfers_after_chip(3, R24, 10) == 3      # kept from 2024-25, no +1
    assert free_transfers_after_chip(2, R23, 10) == 1      # reset before 2024-25
    assert free_transfers_after_chip(1, R25, 16) == 5      # AFCON top-up still applies


# ---------------------------------------------------------------- fixtures
POS = {**{i: "GK" for i in (1, 2)}, **{i: "DEF" for i in range(3, 8)},
       **{i: "MID" for i in range(8, 13)}, **{i: "FWD" for i in range(13, 16)}}
PICKS = list(range(1, 16))


def _frames(gws, base=5.0, bench_boost_week=None, cap_week=None):
    X = pd.DataFrame(base, index=PICKS, columns=gws)
    nf = pd.DataFrame(1, index=PICKS, columns=gws)
    if bench_boost_week is not None:          # a double gameweek for the whole squad
        X[bench_boost_week] = 2 * base
        nf[bench_boost_week] = 2
    if cap_week is not None:
        X.loc[8, cap_week] = 25.0
    return X, nf


def _market(rules=R25):
    c = pd.DataFrame({"element": PICKS, "position": [POS[e] for e in PICKS],
                      "team": PICKS, "cost": 50})
    return Market(c, PICKS, {e: 50 for e in PICKS}, 250, rules, POS)


def test_lineup_value_counts_captain_twice_and_bench_on_boost():
    x = {e: 1.0 for e in PICKS} | {8: 10.0}
    assert lineup_value(PICKS, x, POS) == 10 + 10 + 10      # 10 others + captain twice
    assert lineup_value(PICKS, x, POS, bench_boost=True) == 30 + 4


def test_far_doubles_are_masked():
    gw = 5
    gws = list(range(gw, gw + LOOKAHEAD + 4))
    far = gw + LOOKAHEAD + 2
    X, nf = _frames(gws, bench_boost_week=far)
    m = mask_far_doubles(X, nf, gw)
    assert m.loc[2, far] == 5.0                    # 10 over 2 fixtures -> one fixture
    near = gw + 1
    X2, nf2 = _frames(gws, bench_boost_week=near)
    assert mask_far_doubles(X2, nf2, gw).loc[2, near] == 10.0   # visible double kept


def test_bench_boost_waits_for_a_visible_double():
    chips = ChipState(R25)
    for c in ("3xc", "freehit", "wildcard"):
        chips.played[{"3xc": 1, "freehit": 2, "wildcard": 3}[c]] = c
    gw = 6
    gws = list(range(gw, 20))
    X, nf = _frames(gws, bench_boost_week=gw + 2)
    call = decide(gw, chips, 38, PICKS, _market(), X, nf, None, None)
    assert call.chip is None and call.best_later["bboost"] > call.gains["bboost"]
    X, nf = _frames(gws, bench_boost_week=gw)
    assert decide(gw, chips, 38, PICKS, _market(), X, nf, None, None).chip == "bboost"


def test_unannounced_far_double_does_not_hold_a_chip_back():
    chips = ChipState(R25)
    chips.played.update({1: "freehit", 2: "wildcard", 3: "bboost"})
    gw = 6
    gws = list(range(gw, 20))
    X, nf = _frames(gws, cap_week=gw)
    X.loc[8, gw + LOOKAHEAD + 3] = 40.0            # a huge week, but via a hidden double
    nf.loc[8, gw + LOOKAHEAD + 3] = 2
    call = decide(gw, chips, 38, PICKS, _market(), X, nf, None, None)
    assert call.chip == "3xc"                      # 25 now beats 40/2 = 20 later


def test_crunch_plays_a_chip_when_weeks_run_out():
    chips = ChipState(R25)
    chips.played.update({1: "freehit", 2: "wildcard"})
    gw = 18                                         # 2 weeks left, 2 chips expiring at 19
    X, nf = _frames([18, 19], cap_week=19)
    call = decide(gw, chips, 38, PICKS, _market(), X, nf, None, None)
    assert call.chip == "bboost"                    # TC saved for its better week


# ---------------------------------------------------------------- your seasons
def test_manager_history_and_table(tmp_path):
    d = tmp_path / "raw" / "2026-27" / "20261209T2029Z_post_gw"
    d.mkdir(parents=True)
    hist = {"past": [{"season_name": "2025/26", "total_points": 2165, "rank": 1312243}],
            "chips": [{"name": "bboost", "event": 2}],
            "current": [{"event": 1, "points": 50, "event_transfers_cost": 0,
                         "total_points": 50, "overall_rank": 10},
                        {"event": 2, "points": 60, "event_transfers_cost": 4,
                         "total_points": 106, "overall_rank": 9}]}
    with gzip.open(d / "history.json.gz", "wt") as f:
        json.dump(hist, f)
    mh = load_manager(tmp_path)
    assert mh.season_totals["2025-26"] == (2165, 1312243)
    gw = pd.DataFrame({"season": ["2026-27"] * 6, "gw": [1, 2, 3] * 2,
                       "strategy": ["model"] * 3 + ["model_chips"] * 3,
                       "points": [55, 60, 70, 55, 70, 70], "chip": [None] * 4 + ["3xc", None],
                       "chip_gain_proj": [None] * 4 + [8.0, None],
                       "chip_points": [None] * 4 + [10, None]})
    t = manager_table(gw, mh).iloc[0]
    assert (t.gws, t.you, t.model, t.model_chips) == (2, 106, 115, 125)   # same 2 GWs
    c = chip_weeks(gw, mh)
    assert list(c["who"]) == ["tool", "you"] and list(c["gw"]) == [2, 2]


def test_switched_off_chip_is_never_available():
    c = ChipState(R25, allowed=("freehit", "bboost", "3xc"))
    assert not c.can_play("wildcard", 5) and "wildcard" not in c.available(5)
    assert c.can_play("freehit", 5)
