"""Chip windows and chips held come from the API tables, never hardcoded."""
import pandas as pd

from engine.chips.windows import ApiChips, windows

API = pd.DataFrame({"name": ["wildcard", "wildcard", "freehit", "freehit", "bboost", "bboost",
                             "3xc", "3xc"],
                    "start_event": [2, 20, 2, 20, 1, 20, 1, 20],
                    "stop_event": [19, 38, 19, 38, 19, 38, 19, 38]})
USED = pd.DataFrame({"name": ["3xc", "freehit", "wildcard", "bboost"], "event": [3, 9, 13, 14]})


def test_windows_mark_first_half_used():
    w = windows(API, USED)
    assert len(w) == 8
    assert {x.chip for x in w if x.used_gw} == {"3xc", "freehit", "wildcard", "bboost"}
    assert all(x.start == 20 for x in w if x.used_gw is None)


def test_nothing_available_before_second_set_opens():
    c = ApiChips(windows(API, USED))
    assert c.available(15) == []
    assert [x.chip for x in c.held(15)] == ["wildcard", "freehit", "bboost", "3xc"]
    assert c.expiry("bboost", 15) == 38
    assert c.available(20) == ["wildcard", "freehit", "bboost", "3xc"]


def test_made_up_season_follows_api():   # one set, Triple Captain only GW10-30
    api = pd.DataFrame({"name": ["3xc"], "start_event": [10], "stop_event": [30]})
    c = ApiChips(windows(api, USED.iloc[:0]))
    assert c.available(9) == [] and c.available(10) == ["3xc"] and c.expiry("3xc", 12) == 30


def test_one_chip_per_gw():
    c = ApiChips(windows(API, USED), played={21: "bboost"})
    assert c.available(21) == []
