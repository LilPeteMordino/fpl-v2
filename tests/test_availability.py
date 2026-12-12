"""Chance of playing per match: FPL flags, return dates, bans and loan rules."""
from datetime import date, datetime, timezone

import pandas as pd
import pytest

from backtest.frozen import load_frozen
from engine.live import load_inputs, project_gws
from engine.model.availability import fixture_availability, loan_gws, return_date
from engine.model.config import ModelConfig
from engine.model.project import project
from tests.pinned import DATA

D = date(2026, 12, 11)
NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
LOAN15 = '[{"property":"loan_ineligible","notes":"x","gameweek":15,"url":null}]'


@pytest.mark.parametrize("news,asof,want", [
    ("Thigh injury - Expected back 20 Dec", D, date(2026, 12, 20)),
    ("Suspended until 19 Dec", D, date(2026, 12, 19)),
    ("Hamstring injury - Expected back 1 Feb", D, date(2027, 2, 1)),
    ("Knee injury - Expected back 12 Dec", date(2026, 12, 14), date(2026, 12, 12)),
    ("Knee injury - Expected back 30 Dec", date(2027, 1, 2), date(2026, 12, 30)),
    ("Knee injury - Expected back 1 Apr", date(2026, 8, 16), date(2027, 4, 1)),    # far off
    ("Knee injury - Expected back 10 May", date(2026, 11, 1), date(2027, 5, 10)),
    ("Knee injury - Expected back 20 Aug", date(2027, 3, 1), date(2026, 8, 20)),
    ("Knee injury - Unknown return date", D, None),
    ("Has joined Hull on loan until January", D, None),
    ("Expected back 31 Feb", D, None), ("", D, None), (None, D, None),
    (float("nan"), D, None)])
def test_return_date(news, asof, want):
    assert return_date(news, asof) == want


def test_loan_gws():
    assert loan_gws(LOAN15) == {15}
    assert loan_gws('[{"property":"suspension_risk","gameweek":null}]') == set()
    for bad in (None, float("nan"), "", "{oops", "[1, 2]", '{"a": 1}',
                '[{"property":"loan_ineligible","gameweek":null}]',
                '[{"property":"loan_ineligible","gameweek":"TBC"}]',
                '[{"property":"loan_ineligible","gameweek":[1]}]'):
        assert loan_gws(bad) == set()


SCHED = pd.DataFrame({"fixture": [1, 2, 3, 4], "gw": [15, 16, 16, 17],
                      "team_h": [1, 2, 1, 3], "team_a": [9, 1, 8, 1],
                      "kickoff_time": ["2026-12-13T14:00:00Z", "2026-12-20T14:00:00Z",
                                       "2026-12-23T20:00:00Z", "2026-12-27T14:00:00Z"]})


def frame(status, chance=None, news="", risks=None):
    return pd.DataFrame({"id": [7], "team": [1], "status": [status], "news": [news],
                         "chance_of_playing_next_round": [chance], "scout_risks": [risks]})


def factors(players, sched=SCHED):
    a = fixture_availability(players, sched, 15, D).set_index("fixture")["factor"]
    return [float(a.get(f, 1.0)) for f in sched["fixture"]]


@pytest.mark.parametrize("player,want", [
    pytest.param(frame("a"), [1, 1, 1, 1], id="fit"),
    pytest.param(frame("d", 75, "Knock - 75% chance of playing"), [.75, 1, 1, 1], id="doubt"),
    pytest.param(frame("i", 0, "Knee injury - Unknown return date"), [0, 0, 0, 0],
                 id="injury_unknown"),
    pytest.param(frame("i", 0, "Knee injury - Expected back 23 Dec"), [0, 0, 1, 1],
                 id="injury_midweek"),
    pytest.param(frame("i", 0, "Knee injury - Expected back 13 Dec"), [0, 1, 1, 1],
                 id="injury_back_on_next_match_day"),
    pytest.param(frame("s", 0, "Suspended until 13 Dec"), [1, 1, 1, 1], id="ban_ends_next"),
    pytest.param(frame("s", 0, "Suspended until 20 Dec"), [0, 1, 1, 1], id="ban_one_match"),
    pytest.param(frame("s", 0, "Suspended"), [0, 0, 0, 0], id="ban_without_date"),
    pytest.param(frame("u", 0, "Has joined X permanently"), [0, 0, 0, 0], id="left"),
    pytest.param(frame("a", None, "", LOAN15), [0, 1, 1, 1], id="loan"),
    pytest.param(frame("n", 0, "", LOAN15), [0, 1, 1, 1], id="ineligible_status"),
    pytest.param(frame("a", None, "", "{oops"), [1, 1, 1, 1], id="unreadable_risks"),
])
def test_factors(player, want):
    assert factors(player) == want


def test_next_gw_double_keeps_the_second_match():
    """FPL's 0% is about his team's next match; the return date covers the one after it."""
    def go(news):
        a = fixture_availability(frame("i", 0, news), SCHED[SCHED["gw"] >= 16], 16, D)
        a = a.set_index("fixture")["factor"]
        return [float(a.get(f, 1.0)) for f in (2, 3, 4)]
    assert go("x - Expected back 23 Dec") == [0, 1, 1]
    assert go("x - Expected back 20 Dec") == [0, 1, 1]
    assert go("x - Expected back 24 Dec") == [0, 0, 1]
    assert go("x - Unknown return date") == [0, 0, 0]


def test_flags_belong_to_the_snapshots_next_gameweek(tmp_path):
    """After the deadline, until new data comes, a 75% doubt was about the GW just started."""
    import shutil
    shutil.copytree(DATA, tmp_path / "data")
    late = load_inputs(tmp_path / "data", datetime(2026, 12, 12, 14, 0, tzinfo=timezone.utc))
    assert late.gw == 16
    a = late.avail.set_index("element")
    assert 356 not in a.index                        # Virgil, 75% for GW15
    assert (a.loc[165, "factor"] == 0).all()         # João Pedro, unknown return date


def test_fit_player_has_no_rows():
    assert fixture_availability(frame("a"), SCHED, 15, D).empty
    assert fixture_availability(frame("a", 100), SCHED, 15, D).empty


def test_unknown_kickoff_uses_the_gameweek():
    s = SCHED.copy()
    s.loc[2, "kickoff_time"] = None                  # GW16's other match is on 20 Dec
    assert factors(frame("i", 0, "x - Expected back 20 Dec"), s) == [0, 1, 1, 1]
    assert factors(frame("i", 0, "x - Expected back 23 Dec"), s) == [0, 0, 0, 1]


def test_notes():
    def note(p, fixture=1):
        return fixture_availability(p, SCHED, 15, D).set_index("fixture").at[fixture, "note"]
    assert note(frame("d", 75)) == "75% chance of playing"
    assert note(frame("i", 0, "x - Unknown return date")) == "flagged out"
    assert note(frame("i", 0, "x - Expected back 23 Dec"), 2) == "out until 23 Dec"
    assert note(frame("a", None, "", LOAN15)) == "can't face his parent club"


# ---------------------------------------------------------------- real data (pinned)
@pytest.fixture(scope="module")
def inp():
    return load_inputs(DATA, NOW)


@pytest.fixture(scope="module")
def proj(inp):
    cfg, _, _ = load_frozen()
    return project_gws(inp, cfg, [15, 16, 17, 18, 19])


def test_next_gw_numbers_unchanged(proj):
    """Captured before availability became per match: the next GW must not move."""
    n = proj[proj["gw"] == 15].set_index("element")["xpts"]
    assert n.sum() == pytest.approx(841.0872969572314, abs=1e-9)
    assert (n[12], n[372]) == (0.0, 0.0)
    assert n[204] == pytest.approx(1.5916208362416175, abs=1e-9)
    assert n[411] == pytest.approx(6.4352637182426236, abs=1e-9)


def test_later_weeks_corrected(proj):
    x = proj.pivot(index="element", columns="gw", values="xpts")
    for e in (12, 372):                              # Saka, Mac Allister
        assert x.at[e, 15] == 0 and x.at[e, 16] > 0
    assert (x.loc[165] == 0).all()                   # João Pedro: unknown return date
    assert x.at[160, 16] == 0 and x.at[160, 17] > 0  # Garnacho: faces Chelsea in GW16
    why = proj.set_index(["element", "gw"])
    assert "can't face his parent club" in why.at[(160, 16), "why"]
    assert why.at[(160, 16), "avail_note"] == "can't face his parent club"
    assert why.at[(411, 15), "avail_note"] == ""


def test_double_gw_one_match_missed(inp):
    cfg, _, _ = load_frozen()
    cfg = cfg.with_(availability="given")
    v = inp.view
    two = v._schedule[(v._schedule["gw"].isin([16, 17]))
                      & ((v._schedule["team_h"] == 14) | (v._schedule["team_a"] == 14))]
    first, second = two.sort_values("gw")["fixture"]
    late = project(v, [17], cfg, None).set_index("element").at[372, "xpts"]
    import copy
    v2 = copy.copy(v)
    v2._schedule = v._schedule.assign(
        gw=v._schedule["gw"].where(v._schedule["fixture"] != second, 16))
    av = pd.DataFrame({"element": [372], "fixture": [first], "factor": [0.0],
                       "note": ["flagged out"], "override": [False]})
    r = project(v2, [16], cfg, av).set_index("element").loc[372]
    assert r["n_fix"] == 2 and late > 0 and r["avail"] == 0.5
    assert r["xpts"] == pytest.approx(late)


@pytest.mark.parametrize("mode", ["proxy", "off"])
def test_backtest_modes_ignore_availability(inp, mode):
    cfg = ModelConfig(availability=mode)
    pd.testing.assert_frame_equal(project(inp.view, [15, 16], cfg),
                                  project(inp.view, [15, 16], cfg, inp.avail))
