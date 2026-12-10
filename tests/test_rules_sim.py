"""Rules simulator checked against hand-worked gameweeks."""
import pandas as pd
import pytest

from engine.rules import RULES, defcon_points, points_from_stats
from engine.sim.chips import ChipError, ChipState
from engine.sim.gameweek import score_gameweek
from engine.sim.squad import (RuleViolation, Squad, apply_transfers, initial_squad,
                              roll_free_transfers, sell_price, validate_squad)

R25 = RULES["2025-26"]
R23 = RULES["2023-24"]

# ---------------------------------------------------------------- sell price
@pytest.mark.parametrize("bought,now,expected", [
    (50, 50, 50), (50, 51, 50), (50, 52, 51), (50, 53, 51), (50, 55, 52),
    (50, 49, 49), (50, 45, 45), (100, 107, 103),
])
def test_sell_price(bought, now, expected):
    assert sell_price(bought, now) == expected


# ---------------------------------------------------------------- a toy league
def toy():
    """15 players: 2 GK, 5 DEF, 5 MID, 3 FWD on distinct-enough clubs + 3 spares."""
    pos = {1: "GK", 2: "GK", 3: "DEF", 4: "DEF", 5: "DEF", 6: "DEF", 7: "DEF",
           8: "MID", 9: "MID", 10: "MID", 11: "MID", 12: "MID", 13: "FWD", 14: "FWD",
           15: "FWD", 16: "MID", 17: "FWD", 18: "DEF"}
    team = {e: (e % 7) + 1 for e in pos}
    team[16], team[17], team[18] = 10, 11, 12
    price = {e: 60 for e in pos}
    price.update({1: 45, 2: 40})
    return pos, team, price


def test_initial_squad_budget_and_shape():
    pos, team, price = toy()
    sq = initial_squad(range(1, 16), price, pos, team, R25)
    assert sq.bank == 1000 - (45 + 40 + 13 * 60)
    with pytest.raises(RuleViolation):
        initial_squad(list(range(1, 15)) + [16], price, pos, team, R25)  # 6 MID


def test_three_per_club():
    pos, team, _ = toy()
    team = {e: 1 if e <= 4 else e for e in pos}
    with pytest.raises(RuleViolation, match="club"):
        validate_squad(range(1, 16), pos, team, R25)


def test_mid_season_move_over_club_limit():
    pos, team, price = toy()
    sq = initial_squad(range(1, 16), price, pos, team, R25)
    moved = dict(team)
    club = team[1]
    for e in (3, 4, 5, 6):          # four owned players now at the same club
        moved[e] = club
    moved[1] = 99
    # keeping them is allowed; a transfer that doesn't touch the club is fine
    apply_transfers(sq, [13], [17], price, pos, moved, R25)
    # but adding a fifth from that club is not
    moved[18] = club
    with pytest.raises(RuleViolation, match="club"):
        apply_transfers(sq, [7], [18], price, pos, moved, R25)


def test_transfer_uses_sell_price_and_hit():
    pos, team, price = toy()
    sq = initial_squad(range(1, 16), price, pos, team, R25)
    sq.free_transfers = 1
    bank0 = sq.bank
    now = dict(price)
    now[8] = 65                      # bought 6.0, now 6.5 -> sells for 6.2
    now[16] = 64
    sq2, hits = apply_transfers(sq, [8], [16], now, pos, team, R25)
    assert sq2.bank == bank0 + 62 - 64
    assert hits == 0 and sq2.free_transfers == 0
    sq3, hits = apply_transfers(sq2, [13], [17], now, pos, team, R25)
    assert hits == 4                 # second transfer with no FT left
    assert sq3.picks[17] == 60       # purchase price recorded


def test_transfer_not_enough_money():
    pos, team, price = toy()
    sq = initial_squad(range(1, 16), price, pos, team, R25)
    now = dict(price)
    now[16] = 60 + sq.bank + 1
    with pytest.raises(RuleViolation, match="money"):
        apply_transfers(sq, [8], [16], now, pos, team, R25)


def test_transfer_like_for_like():
    pos, team, price = toy()
    sq = initial_squad(range(1, 16), price, pos, team, R25)
    with pytest.raises(RuleViolation):
        apply_transfers(sq, [3], [16], price, pos, team, R25)  # DEF out, MID in


@pytest.mark.parametrize("rules,left,gw,expected", [
    (R23, 0, 5, 1), (R23, 1, 5, 2), (R23, 2, 5, 2),          # 2023-24: cap 2
    (R25, 4, 5, 5), (R25, 5, 5, 5), (R25, 0, 5, 1),          # 2025-26: cap 5
    (R25, 0, 16, 5), (R25, 1, 16, 5),                         # AFCON GW16 reset to 5
])
def test_free_transfer_banking(rules, left, gw, expected):
    assert roll_free_transfers(left, rules, gw) == expected


# ---------------------------------------------------------------- scoring a GW
def gw_setup():
    pos, _, _ = toy()
    lineup = [1, 3, 4, 5, 8, 9, 10, 11, 13, 14, 15]   # 3-4-3
    bench = [2, 6, 7, 12]
    pts = {e: 2 for e in pos}
    mins = {e: 90 for e in pos}
    return pos, lineup, bench, pts, mins


def test_captain_doubles():
    pos, lineup, bench, pts, mins = gw_setup()
    pts[13] = 10
    r = score_gameweek(lineup, bench, 13, 14, pts, mins, pos)
    assert r.points == 10 * 2 + 2 * 10
    assert r.captain == 13 and r.captain_points == 10


def test_vice_takes_over_when_captain_blanks():
    pos, lineup, bench, pts, mins = gw_setup()
    mins[13], pts[13] = 0, 0
    pts[14] = 7
    r = score_gameweek(lineup, bench, 13, 14, pts, mins, pos)
    assert r.captain == 14 and r.captain_points == 7


def test_no_multiplier_if_both_blank():
    pos, lineup, bench, pts, mins = gw_setup()
    for e in (13, 14):
        mins[e], pts[e] = 0, 0
    r = score_gameweek(lineup, bench, 13, 14, pts, mins, pos)
    assert r.captain is None


def test_autosub_respects_formation_and_order():
    pos, lineup, bench, pts, mins = gw_setup()
    # starting DEF 3 plays 0: XI would have only 2 DEF, so the first bench player
    # that keeps a valid formation must be a DEF (6), even though bench order is 6,7,12
    mins[3], pts[3] = 0, 0
    pts[6] = 5
    r = score_gameweek(lineup, bench, 13, 14, pts, mins, pos)
    assert r.autosubs == [(3, 6)]
    # a MID (9) blanks: first outfield bench player with minutes is DEF 6 -> valid 4-3-3
    pos2, lineup2, bench2, pts2, mins2 = gw_setup()
    mins2[9], pts2[9] = 0, 0
    r2 = score_gameweek(lineup2, bench2, 13, 14, pts2, mins2, pos2)
    assert r2.autosubs == [(9, 6)]


def test_gk_only_replaced_by_gk():
    pos, lineup, bench, pts, mins = gw_setup()
    mins[1] = 0
    mins[2] = 0
    r = score_gameweek(lineup, bench, 13, 14, pts, mins, pos)
    assert r.autosubs == []           # bench GK also didn't play; outfielders can't go in goal


def test_double_gameweek_points_summed_by_caller():
    pos, lineup, bench, pts, mins = gw_setup()
    pts[13], mins[13] = 2 + 9, 90 + 20   # two fixtures already summed
    r = score_gameweek(lineup, bench, 13, 14, pts, mins, pos)
    assert r.captain_points == 11


# ---------------------------------------------------------------- chips
def test_two_chip_sets_gw19_expiry():
    c = ChipState(R25)
    assert c.can_play("3xc", 19)
    c.play("3xc", 5)
    assert not c.can_play("3xc", 19)          # first-half TC used
    assert c.can_play("3xc", 20)              # second set available from GW20
    c.play("bboost", 19)
    with pytest.raises(ChipError):
        c.play("freehit", 19)                  # one chip per GW


def test_unused_first_half_chip_does_not_carry_over():
    c = ChipState(R25)
    c.play("bboost", 25)
    assert not c.can_play("bboost", 30)        # one per half, even if first-half unused


def test_old_single_set_rules():
    c = ChipState(R23)
    c.play("bboost", 3)
    assert not c.can_play("bboost", 30)        # once per season before 2025-26
    c.play("wildcard", 8)
    assert c.can_play("wildcard", 25)          # but wildcards are one per half


# ---------------------------------------------------------------- DefCon
@pytest.mark.parametrize("pos,cbi,tk,rec,expected", [
    ("DEF", 7, 3, 9, 2), ("DEF", 7, 2, 9, 0), ("MID", 6, 3, 3, 2), ("MID", 6, 3, 2, 0),
    ("FWD", 0, 0, 12, 2), ("GK", 20, 10, 10, 0), ("DEF", 30, 10, 0, 2),   # capped at 2
])
def test_defcon_thresholds(pos, cbi, tk, rec, expected):
    assert int(defcon_points([pos], [cbi], [tk], [rec])[0]) == expected


def test_points_reconstruct_2025_26_exactly():
    from engine.history import load_season
    g = load_season("2025-26").gws
    assert (points_from_stats(g, defcon=True) == g["total_points"]).mean() == 1.0
    # and DefCon actions equal the archive's defensive_contribution column
    from engine.rules import defcon_actions
    a = defcon_actions(g.position, g.clearances_blocks_interceptions, g.tackles, g.recoveries)
    assert (a == g.defensive_contribution).all()


def test_points_reconstruct_pre_defcon():
    from engine.history import load_season
    for s in ("2023-24", "2024-25"):
        g = load_season(s).gws
        assert (points_from_stats(g, defcon=False) == g["total_points"]).mean() == 1.0
