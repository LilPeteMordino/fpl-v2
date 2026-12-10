import pandas as pd

from backtest.v1_chips import V1ChipRule, visible_counts
from engine.rules import RULES
from engine.sim.chips import ChipState

R25, R23 = RULES["2025-26"], RULES["2023-24"]
TEAMS = list(range(1, 21))
SQUAD = list(range(1, 16))
TEAM_OF = {e: e for e in SQUAD}            # player e plays for team e
X = pd.DataFrame(5.0, index=SQUAD, columns=range(1, 39))


def counts(doubles=None, blanks=None):
    c = {g: {t: 1 for t in TEAMS} for g in range(1, 39)}
    for g, ts in (doubles or {}).items():
        for t in ts:
            c[g][t] = 2
    for g, ts in (blanks or {}).items():
        for t in ts:
            c[g][t] = 0
    return c


def call(rule, gw, chips, c, xmins=None, captain=1, prices=None, home=None, opp=None,
         weak=frozenset()):
    return rule.decide(gw, chips, c, SQUAD, SQUAD, TEAM_OF, prices or {}, xmins or
                       {e: 90 for e in SQUAD}, captain, home or {}, opp or {}, set(weak), X)


def test_visible_counts_hides_far_doubles():
    c = counts(doubles={12: [1]})
    assert visible_counts(c, 5, 4)[12][1] == 1
    assert visible_counts(c, 8, 4)[12][1] == 2
    assert visible_counts(c, 5, None)[12][1] == 2


def test_wildcard1_on_rotation_risk_then_bench_boost_next_week():
    rule, chips = V1ChipRule(4), ChipState(R25)
    risky = {e: (30 if e <= 3 else 90) for e in SQUAD}
    assert call(rule, 5, chips, counts(), xmins=risky) is None          # outside GW6-8
    assert call(rule, 6, chips, counts(), xmins=risky) == "wildcard"
    chips.play("wildcard", 6)
    assert call(rule, 7, chips, counts()) == "bboost"


def test_tc1_waits_for_captains_double_only_when_visible():
    c = counts(doubles={15: [1]})
    prem = {1: 120}
    rule = V1ChipRule(4)
    # double not visible yet -> fallback rule fires (premium, home, weak opponent)
    assert call(rule, 9, ChipState(R25), c, prices=prem, home={1: True}, opp={1: 20},
                weak={20}) == "3xc"
    full = V1ChipRule(None)
    assert call(full, 9, ChipState(R25), c, prices=prem, home={1: True}, opp={1: 20},
                weak={20}) is None                                     # hindsight: waits
    assert call(full, 15, ChipState(R25), c) == "3xc"


def test_free_hit_on_biggest_visible_blank_with_squad_player_out():
    c = counts(blanks={10: [1, 2, 16, 17], 12: [1, 2, 3, 16, 17, 18]})
    assert call(V1ChipRule(None), 10, ChipState(R25), c) is None       # GW12 is bigger
    assert call(V1ChipRule(1), 10, ChipState(R25), c) == "freehit"     # GW12 not in view


def test_classic_seasons_hold_tc_bb_fh_for_second_half():
    c = counts(doubles={10: TEAMS})
    assert call(V1ChipRule(None), 10, ChipState(R23), c, captain=1) is None


def test_bench_boost2_and_wildcard2_lead():
    c = counts(doubles={34: TEAMS[:8], 36: TEAMS[:12]})
    rule, chips = V1ChipRule(None), ChipState(R25)
    for c_ in ("3xc", "freehit"):
        chips.played[{"3xc": 21, "freehit": 22}[c_]] = c_
    assert call(rule, 34, chips, c) == "wildcard"                       # 2 GWs before GW36
    chips.play("wildcard", 34)
    assert call(rule, 36, chips, c) == "bboost"
