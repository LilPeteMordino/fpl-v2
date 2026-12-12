"""Step 6 My Team block: formation, sell marks, EO and number-only reasons."""
import pandas as pd

from engine.pages.team import my_team, reason

POSN = ["GK"] * 2 + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3
SQUAD = list(range(1, 16))
FH_NOTE = "last GW was a Free Hit: picks shown are the Free Hit team, not yours"


def cell(gw, short, home):
    return {"gw": gw, "opps": [{"short": short, "home": home}], "att_band": 2, "dfn_band": 3}


GRID = {"gws": list(range(15, 20)), "teams": [
    {"id": 1, "short": "AAA", "cells": [cell(15, "ARS", True), cell(16, "BUR", False),
                                        cell(17, "WOL", True), cell(18, "CHE", True),
                                        cell(19, "LIV", False)]}]}


def rows():
    out = {}
    for e, p in zip(SQUAD, POSN):
        out[e] = {"id": e, "name": f"P{e}", "pos": p, "team_id": 1, "xp1": float(e),
                  "xp5": 5.0 * e, "xmins": 88.0, "status": "a", "news": "", "price": 50}
    out[99] = {"id": 99, "name": "Other", "pos": "MID", "team_id": 1, "xp1": 100.0,
               "xp5": 1.0, "xmins": 90.0, "status": "a", "news": "", "price": 50}
    return out


def x_now():
    return pd.DataFrame([{"element": e, "gw": 15, "xpts": float(e), "xmins": 88.0} for e in SQUAD])


def build(outs=(), eo=None, notes=()):
    return my_team(SQUAD, rows(), x_now(), dict(zip(SQUAD, POSN)), list(outs), eo or {}, GRID,
                   list(notes), 15)


def test_my_team_formation_and_bench():
    t = build()
    assert sum(len(v) for v in t["xi"].values()) == 11
    assert len(t["xi"]["GK"]) == 1 and len(t["bench"]) == 4
    assert t["bench"][0]["pos"] == "GK"
    assert len(t["xi"]["FWD"]) >= 1 and len(t["xi"]["DEF"]) >= 3


def test_sell_marks_match_outs():
    t = build(outs=[12])
    every = [p for v in t["xi"].values() for p in v] + t["bench"]
    assert [p["id"] for p in every if p["sell"]] == [12]
    assert len(every) == 15
    assert all(len(p["next5"]) == 5 for p in every)


def test_reason_uses_numbers_only():
    row = {"pos": "MID", "xmins": 88.0, "status": "a", "news": ""}
    cells = [cell(15, "ARS", True), cell(16, "BUR", False), cell(17, "WOL", True)]
    assert reason(row, 2, cells) == "Top-3 xPts at MID. Next: ARS, bur, WOL. 88 xMins."
    assert reason(row, 7, cells).startswith("#7 xPts at MID.")


def test_reason_flagged_news():
    row = {"pos": "DEF", "xmins": 61.0, "status": "d", "news": "Knock - 75% chance"}
    assert reason(row, 9, []).endswith("61 xMins. Knock - 75% chance")
    row["news"] = ""
    assert reason(row, 9, []).endswith("Flagged.")


def test_freehit_note_passed_through():
    assert build(notes=[FH_NOTE])["notes"] == [FH_NOTE]


def test_no_eo_sample():
    t = build()
    every = [p for v in t["xi"].values() for p in v] + t["bench"]
    assert not t["eo_available"] and all(p["eo_near"] is None for p in every)
    t = build(eo={12: {"near": 30.0, "top": 55.0}})
    p = next(p for v in t["xi"].values() for p in v if p["id"] == 12)
    assert t["eo_available"] and p["eo_near"] == 30.0 and p["eo_top"] == 55.0


def test_rank_pos_among_all_players():
    t = build()
    p12 = next(p for v in t["xi"].values() for p in v if p["id"] == 12)
    assert p12["rank_pos"] == 2                      # only "Other" (100) is above among MIDs


def test_reason_ends_with_availability_note():
    row = {"pos": "MID", "xmins": 45.0, "status": "a", "news": "",
           "avail_note": "GW16: your override: 50% to play. Rested"}
    assert reason(row, 9, []).endswith("45 xMins. GW16: your override: 50% to play. Rested")
