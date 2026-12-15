"""Transfers already made: applied like real transfers, in order, never raising."""
import pandas as pd
import pytest

from engine.made import Made, apply_made
from engine.overrides import MadeEntry
from engine.rules import rules_for

RULES = rules_for("2026-27")
# Club 8 has ids 3, 4 and 8. 15 owned (ids 1-15: 2 GK, 5 DEF, 5 MID, 3 FWD) plus buyable 20-25.
ROWS = ([(i, 1, i, 45) for i in (1, 2)] + [(i, 2, 8 if i < 5 else i, 50) for i in range(3, 8)]
        + [(i, 3, i, 60) for i in range(8, 13)] + [(i, 4, i, 70) for i in (13, 14, 15)]
        + [(20, 3, 30, 60), (21, 3, 31, 65), (22, 3, 32, 80), (23, 2, 33, 50),
           (24, 3, 8, 60), (25, 3, 34, 200), (26, 4, 35, 40)])
PLAYERS = pd.DataFrame([{"id": i, "element_type": t, "team": c, "now_cost": p,
                         "web_name": f"P{i}"} for i, t, c, p in ROWS])
SQUAD = list(range(1, 16))


def mv(o, i, outs=None):
    return MadeEntry(tuple(outs or (o,)), f"P{o}", i, f"P{i}")


def go(entries, bank=30, ft=2):
    return apply_made(SQUAD, bank, ft, entries, PLAYERS, RULES)


def test_no_entries():
    assert go([]) == Made(SQUAD, 30, 2, 0, [], [])


def test_valid_move_keeps_the_slot():
    m = go([mv(8, 21)])
    assert m.squad == [21 if e == 8 else e for e in SQUAD]
    assert (m.bank, m.ft, m.hits, m.moves, m.problems) == (25, 1, 0, [(8, 21)], [])


def test_chain():
    m = go([mv(8, 20), mv(20, 21)])
    assert 21 in m.squad and 20 not in m.squad and 8 not in m.squad
    assert m.moves == [(8, 20), (20, 21)] and m.ft == 0 and m.hits == 0


def test_namesake_out_matched_in_squad():
    m = go([mv(8, 21, outs=(99, 8))])
    assert m.moves == [(8, 21)] and m.problems == []


@pytest.mark.parametrize("entry,word", [
    (mv(30, 21, outs=(30,)), "isn't in your squad"),
    (mv(8, 9), "already in your squad"),
    (mv(8, 23), "position"),
    (mv(9, 24), "3 players"),
])
def test_rejections(entry, word):
    m = go([entry, mv(10, 22)])
    assert m.moves == [(10, 22)] and len(m.problems) == 1 and word in m.problems[0]
    assert set(m.squad) == (set(SQUAD) - {10}) | {22}


def test_hits():
    m = go([mv(8, 20), mv(9, 21)], ft=1)
    assert (m.ft, m.hits) == (0, 1)


def test_bank_below_zero():
    m = go([mv(8, 25)])
    assert m.moves == [] and m.squad == SQUAD and "bank" in m.problems[0]


def test_bank_is_checked_after_all_moves():
    # 8 -> 22 costs 20 more than the bank has; the later sale 13 -> 26 pays for it
    m = go([mv(8, 22), mv(13, 26)], bank=0)
    assert m.moves == [(8, 22), (13, 26)] and m.bank == 10 and m.problems == []


def test_overspend_drops_moves_from_the_end():
    m = go([mv(13, 26), mv(8, 22), mv(10, 25)], bank=0)
    assert m.moves == [(13, 26), (8, 22)] and m.bank == 10
    assert 10 in m.squad and 25 not in m.squad and "bank" in m.problems[0]


def test_price_rise_after_the_move_keeps_it():
    # sold 8 (60) and bought 21 at 60 with nothing in the bank; 21 has since risen to 62
    p = PLAYERS.copy()
    p.loc[p.id == 21, "now_cost"] = 62
    m = apply_made(SQUAD, 0, 2, [mv(8, 21)], p, RULES)
    assert m.moves == [(8, 21)] and m.bank == 0 and "price" in m.problems[0]


def test_overspend_beyond_price_drift_is_still_dropped():
    m = go([mv(8, 25)], bank=0)
    assert m.moves == [] and "bank" in m.problems[0]


def test_unexpected_data_never_raises():
    dup = pd.concat([PLAYERS, PLAYERS[PLAYERS.id == 21]])     # a duplicated player row
    m = apply_made(SQUAD, 30, 2, [mv(8, 21)], dup, RULES)
    assert m.squad == SQUAD and m.moves == [] and m.problems
