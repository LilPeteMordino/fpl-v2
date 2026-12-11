"""Calendar maths: doubles, blanks, top weeks, clashes."""
import pandas as pd

from engine.chips.calendar import (clashes, doubles_blanks, element_fixture_counts, top_weeks,
                                   unscheduled)


def test_double_and_blank_named():
    fx = pd.DataFrame({"event": [20, 20, 20, None], "team_h": [1, 1, 3, 2],
                       "team_a": [2, 3, 4, 4]})
    teams = pd.DataFrame({"id": [1, 2, 3, 4, 5], "short_name": ["ARS", "AVL", "BOU", "BRE", "BHA"]})
    db = doubles_blanks(fx, teams, [20])
    assert db[20]["doubles"] == ["ARS", "BOU"] and db[20]["blanks"] == ["BHA"]
    assert unscheduled(fx) == 1


def test_top_weeks_skip_none_and_nonpositive():
    assert top_weeks({20: 3.0, 21: None, 22: 5.0, 23: -1.0, 24: 3.0}) == {22: 1, 20: 2, 24: 3}


def test_clash_when_two_chips_share_best_week():
    assert clashes({"bboost": 26, "3xc": 26, "freehit": 31}) == {26}


def test_element_fixture_counts():
    fx = pd.DataFrame({"event": [20, 20, 21], "team_h": [1, 1, 2], "team_a": [2, 3, 3]})
    roster = pd.DataFrame({"element": [10, 11, 12], "team": [1, 2, 4]})
    n = element_fixture_counts(fx, roster, [20, 21])
    assert n.loc[10, 20] == 2 and n.loc[11, 21] == 1 and n.loc[12, 20] == 0
