"""Chip values against the simulated plan, wildcard and Free Hit planners, what-if."""
from datetime import datetime, timezone
from types import SimpleNamespace

import pandas as pd
import pytest

from engine.chips.baseline import simulate_plan
from engine.chips.calendar import top_weeks
from engine.chips.planner import build_plan, chip_values, whatif
from engine.chips.windows import Window
from engine.opt.chips import Market
from engine.sim.squad import validate_squad
from tests.test_chips_baseline import POL, R, market

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
HELD = [Window("wildcard", 20, 38, None), Window("freehit", 20, 38, None),
        Window("bboost", 20, 38, None), Window("3xc", 20, 38, None)]


def _run(X, held=HELD):
    cands, _, squad, pos, team, prices = market()
    weeks = simulate_plan(cands, X, squad, 0, 1, prices, R, POL)
    mk = lambda w: Market(cands, w.before, {e: prices[e] for e in w.before}, w.bank_before, R,
                          pos)
    return weeks, chip_values(weeks, X, mk, held, 5, 0.85), pos, team, prices


def test_freehit_and_wildcard_squads_legal():
    _, X, *_ = market()
    weeks, (values, wc, fh), pos, team, prices = _run(X.loc[:, 30:38])
    assert set(values) == {"wildcard", "freehit", "bboost", "3xc"}
    for sq in list(wc.values()) + list(fh.values()):
        validate_squad(sq, pos, team, R)
        assert sum(prices[e] for e in sq) <= 15 * 50


def test_bboost_best_in_double_week():
    _, X, *_ = market()
    X = X.loc[:, 24:30]
    X[26] = X[26] * 2
    _, (values, _, _), *_ = _run(X)
    assert top_weeks(values["bboost"])[26] == 1


def test_whatif_blocks_chosen_week():
    values = {"3xc": {25: 6.0, 26: 9.0}, "bboost": {25: 4.0, 26: 12.0, 27: 5.0}}
    w = whatif(values, {}, pd.DataFrame(), {}, HELD)
    assert w["3xc"][26]["others"]["bboost"]["before"] == [26, 12.0]
    assert w["3xc"][26]["others"]["bboost"]["after"] == [27, 5.0]


def test_whatif_wildcard_revalues_bboost():
    cands, X, squad, pos, *_ = market()
    X = X.loc[:, 20:30].copy()
    strong = list(range(1, 16))
    X.loc[[2, 7, 12, 15], 21] = 10.0          # the wildcard squad's bench in GW21
    values = {"wildcard": {20: 5.0}, "bboost": {21: 1.0, 22: 1.0, 30: 3.0}}
    w = whatif(values, {20: strong}, X, pos, HELD)
    o = w["wildcard"][20]["others"]["bboost"]
    assert o["before"] == [30, 3.0] and o["after"][0] == 21 and o["after"][1] > 3.0


def _inp(gw):
    cands, X, squad, pos, team, prices = market()
    players = pd.DataFrame({"id": cands["element"], "web_name": [f"P{e}" for e in cands["element"]],
                            "element_type": cands["position"].map({"GK": 1, "DEF": 2, "MID": 3,
                                                                   "FWD": 4}),
                            "team": cands["team"], "now_cost": cands["cost"]})
    inp = SimpleNamespace(gw=gw, season="2026-27", rules=R, players=players, cands=cands, pos=pos,
                          team=team, prices=prices, squad=squad, bank=0, ft=1)
    teams = pd.DataFrame({"id": range(1, 21), "short_name": [f"T{i}" for i in range(1, 21)]})
    fx = pd.DataFrame({"event": [g for g in range(gw, 39) for _ in range(10)],
                       "team_h": [i for _ in range(gw, 39) for i in range(1, 20, 2)],
                       "team_a": [i for _ in range(gw, 39) for i in range(2, 21, 2)]})
    return inp, X.loc[:, gw:38], teams, fx


API = pd.DataFrame({"name": ["wildcard", "wildcard", "freehit", "freehit", "bboost", "bboost",
                             "3xc", "3xc"],
                    "start_event": [2, 20, 2, 20, 1, 20, 1, 20],
                    "stop_event": [19, 38, 19, 38, 19, 38, 19, 38]})


def test_values_none_outside_window():
    inp, X, teams, fx = _inp(15)
    used = pd.DataFrame({"name": ["3xc", "freehit", "wildcard", "bboost"], "event": [3, 9, 13, 14]})
    X = X.loc[:, 15:24].copy()
    X.loc[50:94, 22] = 12.0                   # a week where the rest of the game spikes
    plan = build_plan(inp, X, fx, teams, used, API, POL, "test", "20261212T1200Z", NOW)
    early = [w for w in plan["weeks"] if w["gw"] < 20]
    assert len(early) == 5 and all(v is None for w in early for v in w["values"].values())
    assert set(early[0]["values"]) == {"wildcard", "freehit", "bboost", "3xc"}
    assert plan["wildcard"]["gw"] == 20 and plan["freehit"][0]["gw"] == 22
    assert len(plan["freehit"][0]["squad"]) == 15 and plan["freehit"][0]["captain"]
    assert [w["far"] for w in plan["weeks"]] == [g > 20 for g in range(15, 25)]
    assert "20" in plan["whatif"]["bboost"]


def test_no_chips_left_plan_is_empty():
    inp, X, teams, fx = _inp(25)
    used = pd.DataFrame({"name": ["3xc", "freehit", "wildcard", "bboost"] * 2,
                         "event": [3, 9, 13, 14, 21, 22, 23, 24]})
    plan = build_plan(inp, X, fx, teams, used, API, POL, "test", "20261212T1200Z", NOW)
    assert plan["wildcard"] is None and plan["freehit"] == [] and plan["whatif"] == {}
    assert all(v is None for w in plan["weeks"] for v in w["values"].values())
    assert plan["schema"] == 1 and plan["meta"]["gw"] == 25


def test_last_gw_truncates_wildcard_horizon():
    _, X, *_ = market()
    _, (values, wc, _), *_ = _run(X.loc[:, 37:38], [Window("wildcard", 20, 38, None)])
    assert set(values["wildcard"]) == {37, 38} and set(wc) == {37, 38}


def _flag_case(bb_used: bool):
    from engine.chips.windows import ApiChips, windows
    inp, X, teams, fx = _inp(20)
    X = X.copy()
    X.loc[inp.squad, 20] = 10.0                        # a double for the whole squad
    n_fix = pd.DataFrame(1, index=X.index, columns=X.columns)
    n_fix.loc[inp.squad, 20] = 2
    api_rows = pd.DataFrame({"name": ["bboost"], "start_event": [20], "stop_event": [38]})
    used = pd.DataFrame({"name": ["bboost"] if bb_used else [], "event": [20] if bb_used else []})
    api = ApiChips(windows(api_rows, used))
    rec = SimpleNamespace(gw=20, squad=list(inp.squad))
    return inp, rec, X, n_fix, api


def test_flag_matches_decide():
    from engine.chips.planner import chip_flag
    from engine.opt.chips import decide
    for used, want in ((False, "bboost"), (True, None)):
        inp, rec, X, n_fix, api = _flag_case(used)
        f = chip_flag(inp, rec, X, n_fix, api)
        m = Market(inp.cands, inp.squad, dict(inp.prices), inp.bank, inp.rules, inp.pos)
        d = decide(20, api, 38, rec.squad, m, X, n_fix, None, None, sight=None)
        assert f.chip == d.chip == want
    inp, rec, X, n_fix, api = _flag_case(False)
    f = chip_flag(inp, rec, X, n_fix, api)
    assert f.best["bboost"][0] == 20 and round(f.gain, 1) == 40.0


@pytest.mark.slow
def test_flag_none_before_window():
    import pathlib
    data = pathlib.Path(__file__).resolve().parent.parent / "data"
    if not (data / "manifest.jsonl").exists():
        pytest.skip("no snapshot data")
    from backtest.frozen import load_frozen
    from engine.chips.calendar import element_fixture_counts
    from engine.chips.planner import chip_flag
    from engine.chips.windows import ApiChips, windows
    from engine.live import load_inputs, project_gws, recommend
    from engine.store.snapshots import latest_table
    cfg, pol, _ = load_frozen()
    rec = recommend(data, NOW, cfg, pol)
    inp = load_inputs(data, NOW)
    X = project_gws(inp, cfg, list(range(15, 39))).pivot(index="element", columns="gw",
                                                          values="xpts")
    n_fix = element_fixture_counts(latest_table(data, "fixtures"), inp.roster, list(range(15, 39)))
    api = ApiChips(windows(latest_table(data, "chips"), latest_table(data, "my_chips")))
    f = chip_flag(inp, rec, X, n_fix, api)
    assert f.chip is None and set(f.best) == {"freehit", "bboost", "3xc"}
    assert all(g >= 20 for g, _ in f.best.values())


@pytest.mark.slow
def test_both_sets_held_values_stay_in_the_earliest_window():
    inp, X, teams, fx = _inp(15)
    X = X.copy()
    X.loc[8, 30] = 40.0                        # a Triple Captain spike in the second half
    none_used = pd.DataFrame({"name": [], "event": []})
    plan = build_plan(inp, X.loc[:, 15:32], fx, teams, none_used, API, POL, "t", "x", NOW)
    tc = {w["gw"]: w["values"]["3xc"] for w in plan["weeks"]}
    assert all(tc[g] is not None for g in range(15, 20))
    assert all(tc[g] is None for g in range(20, 33))
    assert all(w["gw"] <= 19 for w in plan["weeks"] if "3xc" in w["top"])


def test_wildcard_cost_of_waiting_none_at_window_end():
    inp, X, teams, fx = _inp(19)
    none_used = pd.DataFrame({"name": [], "event": []})
    plan = build_plan(inp, X.loc[:, 19:24], fx, teams, none_used, API, POL, "t", "x", NOW)
    wc = plan["wildcard"]
    assert wc["gw"] == 19 and wc["gain_next"] is None and wc["cost_of_waiting"] is None
