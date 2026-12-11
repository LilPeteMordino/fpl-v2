"""Step 6 fixture ticker grid, from the engine's own team ratings."""
import math

import pandas as pd
import pytest

from engine.pages.fixtures import band_of, fixture_grid

TEAMS = pd.DataFrame({"id": [1, 2, 3], "short_name": ["AAA", "BBB", "CCC"],
                      "name": ["Alpha", "Beta", "Gamma"]})


def fx(rows):
    return pd.DataFrame(rows, columns=["event", "team_h", "team_a"])


def test_grid_double_and_blank():
    f = fx([(15, 1, 2), (16, 3, 1), (16, 1, 2), (17, 2, 3)])
    att = {1: 1.0, 2: 1.2, 3: 0.8}
    dfn = {1: 1.0, 2: 0.9, 3: 1.3}
    base = (1.5, 1.1)
    g = fixture_grid(f, TEAMS, att, dfn, base, [15, 16, 17])
    a = next(t for t in g["teams"] if t["short"] == "AAA")
    c16, c17 = a["cells"][1], a["cells"][2]
    assert len(c16["opps"]) == 2 and c16["double"]
    assert {o["short"] for o in c16["opps"]} == {"BBB", "CCC"}
    assert c17["opps"] == [] and c17["att"] is None and c17["dfn"] is None
    assert c17["att_band"] is None
    xg = [dfn[2] * 1.5, dfn[3] * 1.1, dfn[2] * 1.5]      # GW15 home v B, GW16 away C, home B
    assert a["att_run"] == pytest.approx(sum(xg))
    xga = [att[2] * 1.1, att[3] * 1.5, att[2] * 1.1]
    assert a["dfn_run"] == pytest.approx(sum(math.exp(-v) for v in xga))
    assert c16["att"] == pytest.approx(max(dfn[3] * 1.1, dfn[2] * 1.5))
    assert c16["dfn"] == pytest.approx(min(att[3] * 1.5, att[2] * 1.1))


def test_grid_home_away_uses_base():
    f = fx([(15, 1, 2)])
    g = fixture_grid(f, TEAMS, {}, {}, (1.5, 1.1), [15])
    a = next(t for t in g["teams"] if t["short"] == "AAA")
    cell = a["cells"][0]
    assert cell["att"] == pytest.approx(1.5) and cell["dfn"] == pytest.approx(1.1)
    assert cell["opps"] == [{"short": "BBB", "home": True}]
    b = next(t for t in g["teams"] if t["short"] == "BBB")
    assert b["cells"][0]["opps"] == [{"short": "AAA", "home": False}]
    assert g["gws"] == [15] and len(g["teams"]) == 3


def test_band_of_quintiles():
    v = list(range(1, 11))
    assert band_of(v, 10, True) == 1 and band_of(v, 1, True) == 5
    assert band_of(v, 1, False) == 1 and band_of(v, 10, False) == 5
    assert band_of(v, 5, True) == 3


def test_runs_sort_easiest():
    dfn = {1: 0.6, 2: 1.6, 3: 1.0}
    g = fixture_grid(fx([(15, 1, 3), (16, 2, 1), (16, 3, 2)]), TEAMS, {}, dfn, (1.4, 1.2), [15, 16])
    runs = {t["short"]: t["att_run"] for t in g["teams"]}
    # A faces C (1.0) and B (1.6); C faces A (0.6) and B (1.6); B faces A (0.6) and C (1.0)
    assert max(runs, key=runs.get) == "AAA"
