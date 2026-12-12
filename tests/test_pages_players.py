"""Step 6 Explorer rows and the player page detail."""
import pandas as pd
import pytest

from engine.pages.players import minutes_label, player_detail, player_rows

TEAMS = pd.DataFrame({"id": [1, 2], "short_name": ["AAA", "BBB"], "name": ["Alpha", "Beta"]})


def players(**over):
    base = {"id": [10, 11, 12], "web_name": ["Salah", "Gabriel", "New"], "team": [1, 2, 1],
            "element_type": [3, 2, 4], "now_cost": [130, 60, 50],
            "selected_by_percent": ["12.5", "30.0", "0.4"], "status": ["a", "d", "a"],
            "news": ["", "Knock - 75% chance", ""], "total_points": [90, 60, 4],
            "minutes": [1200, 1100, 90], "goals_scored": [8, 1, 0], "assists": [5, 0, 0],
            "expected_goals": ["7.1", "0.9", "0.1"], "expected_assists": ["4.0", "0.2", "0"],
            "expected_goals_per_90": [0.5, 0.07, 0.1], "expected_assists_per_90": [0.3, 0.02, 0],
            "penalties_order": [1, None, None], "corners_and_indirect_freekicks_order":
            [None, None, None], "direct_freekicks_order": [2, None, None],
            "chance_of_playing_next_round": [None, 75, None], "form": ["6.0", "3.0", "0.0"],
            "points_per_game": ["6.4", "4.3", "2.0"], "transfers_in_event": [100, 50, 1],
            "transfers_out_event": [20, 70, 0], "bonus": [10, 3, 0], "clean_sheets": [3, 5, 0],
            "defensive_contribution": [2, 40, 0], "starts": [14, 13, 1]}
    base.update(over)
    return pd.DataFrame(base)


def hist():
    rows = []
    for r in range(1, 11):                                   # Salah GW1-10, 1 pt per GW id
        rows.append({"element": 10, "round": r, "fixture": 100 + r, "total_points": r,
                     "minutes": 90, "opponent_team": 2, "was_home": r % 2 == 1,
                     "expected_goals": "0.5", "expected_assists": "0.2",
                     "expected_goal_involvements": "0.7", "value": 125 + r // 2,
                     "selected": 1000 * r})
    rows.append({"element": 10, "round": 10, "fixture": 200, "total_points": 5, "minutes": 90,
                 "opponent_team": 2, "was_home": False, "expected_goals": "0.1",
                 "expected_assists": "0", "expected_goal_involvements": "0.1", "value": 130,
                 "selected": 9000})                          # GW10 double
    for r in (9, 10):                                        # New: only two GWs
        rows.append({"element": 12, "round": r, "fixture": 300 + r, "total_points": 2,
                     "minutes": 45, "opponent_team": 2, "was_home": True,
                     "expected_goals": "0", "expected_assists": "0",
                     "expected_goal_involvements": "0", "value": 50, "selected": 10})
    return pd.DataFrame(rows)


def x_now():
    rows = []
    for e, xp, xm in ((10, 7.0, 88.0), (11, 4.0, 70.0), (12, 1.0, 20.0)):
        for g in range(11, 16):
            rows.append({"element": e, "gw": g, "xpts": xp, "xmins": xm})
    return pd.DataFrame(rows)


def build(**kw):
    prev = players(now_cost=[128, 60, 50], selected_by_percent=["10.0", "30.0", "0.4"])
    return player_rows(kw.get("players", players()), prev, hist(), kw.get("x", x_now()),
                       pd.Series({10: 30.0, 11: 21.0}), TEAMS, 11)


def test_minutes_label_edges():
    assert minutes_label(80) == "nailed"
    assert minutes_label(79.9) == "likely" and minutes_label(60) == "likely"
    assert minutes_label(59.9) == "rotation risk" and minutes_label(30) == "rotation risk"
    assert minutes_label(29) == "doubtful"


def test_spark_last_8_oldest_first():
    r = {x["id"]: x for x in build()}[10]
    assert r["spark"] == [3, 4, 5, 6, 7, 8, 9, 15]           # GW3-10, GW10 double summed
    assert r["form5"] == 6 + 7 + 8 + 9 + 15
    assert r["last_pts"] == 15 and r["d_pts"] == 15 - 9
    assert r["season_pts"] == 90


def test_spark_short_history():
    rows = {x["id"]: x for x in build()}
    assert rows[12]["spark"] == [2, 2]
    assert rows[11]["spark"] == [] and rows[11]["form5"] == 0 and rows[11]["last_pts"] == 0


def test_week_on_week_changes():
    rows = {x["id"]: x for x in build()}
    s = rows[10]
    assert s["d_price"] == 2 and s["d_own"] == pytest.approx(2.5)
    assert s["xp1"] == pytest.approx(7.0) and s["xp5"] == pytest.approx(35.0)
    assert s["d_xp5"] == pytest.approx(5.0)
    assert rows[12]["d_xp5"] is None
    assert s["mins_label"] == "nailed" and s["team"] == "AAA" and s["pos"] == "MID"
    assert s["avail"] and rows[11]["avail"] and rows[11]["status"] == "d"


def test_unavailable_flag():
    p = players(status=["i", "s", "a"])
    rows = {x["id"]: x for x in build(players=p)}
    assert not rows[10]["avail"] and not rows[11]["avail"] and rows[12]["avail"]


def test_player_detail_groups():
    rows = build()
    grid = {"gws": [11], "teams": [{"id": 1, "short": "AAA", "cells": [{"gw": 11}]}]}
    d = player_detail(10, players(), hist(), {r["id"]: r for r in rows}, grid, TEAMS)
    assert list(d["fields"]) == ["Price and ownership", "Season", "Per 90", "Set pieces",
                                 "Status"]
    assert [h["gw"] for h in d["history"]] == sorted(h["gw"] for h in d["history"])
    assert len(d["history"]) == 10 and d["history"][-1]["pts"] == 15
    assert set(d["sparks"]) == {"pts", "mins", "xgi", "price"}
    assert d["fixtures"] == [{"gw": 11}]
    assert player_detail(999, players(), hist(), {}, grid, TEAMS) is None


def test_status_shown_in_words():
    grid = {"teams": []}
    rows = {r["id"]: r for r in build()}
    d = player_detail(11, players(), hist(), rows, grid, TEAMS)
    assert ("Status", "Doubtful") in d["fields"]["Status"]


def test_avail_note_is_what_fpl_news_does_not_say():
    from engine.pages.players import avail_note
    assert avail_note([(15, ""), (16, "can't face his parent club"), (17, "")]) == \
        "GW16: can't face his parent club"
    assert avail_note([(15, "out until 20 Dec"), (16, "")]) == ""
    assert avail_note([(15, "flagged out"), (16, "your override: 100% to play. Fit")]) == \
        "GW16: your override: 100% to play. Fit"
    assert avail_note([(15, "75% chance of playing; your note: On penalties")]) == \
        "GW15: your note: On penalties"
    assert avail_note([]) == ""


def test_rows_carry_avail_note():
    x = x_now().assign(avail_note="")
    e = int(x["element"].iloc[0])
    x.loc[x.index[x["element"] == e][1], "avail_note"] = "can't face his parent club"
    rows = {r["id"]: r for r in build(x=x)}
    assert rows[e]["avail_note"].endswith(": can't face his parent club")
    assert all(r["avail_note"] == "" for k, r in rows.items() if k != e)
    assert all(r["avail_note"] == "" for r in build())          # projections without notes
