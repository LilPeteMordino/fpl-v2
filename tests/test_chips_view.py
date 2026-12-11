"""Chips page renderer: plan -> HTML. Pure."""
import json
import os
from datetime import datetime, timezone

import pytest

pytest.importorskip("jinja2")
from app.chips_view import render_chips, render_whatif  # noqa: E402

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
P = lambda i, n: {"id": i, "name": n, "pos": "MID", "team": "ARS", "price": 80, "xpts": 30.5}


def plan():
    weeks = []
    for g in range(15, 27):
        v = {c: (None if g < 20 else round(g / 4, 1)) for c in ("wildcard", "freehit", "bboost", "3xc")}
        weeks.append({"gw": g, "far": g > 20, "doubles": ["ARS", "CHE"] if g == 24 else [],
                      "blanks": ["MCI"] if g == 25 else [], "values": v,
                      "top": {"bboost": 1} if g == 24 else {}, "clash": g == 24})
    return {
        "schema": 1,
        "meta": {"season": "2026-27", "gw": 15, "snapshot_ts": "20261212T1200Z",
                 "created_at": "2026-12-12T12:00:00+00:00", "model_version": "t",
                 "run_seconds": 11.2, "unscheduled": 0, "far_after": 20},
        "chips": [{"chip": "bboost", "name": "Bench Boost", "window": [1, 19], "used_gw": 14},
                  {"chip": "bboost", "name": "Bench Boost", "window": [20, 38], "used_gw": None}],
        "weeks": weeks,
        "wildcard": {"gw": 20, "gain": 14.2, "gain_next": 11.0, "cost_of_waiting": 3.2,
                     "ins": [P(1, "Saka")], "outs": [P(2, "Mbeumo")], "squad": [P(1, "Saka")],
                     "bb_after": [[21, 9.4]]},
        "freehit": [{"gw": 24, "gain": 12.3, "squad": [P(1, "Saka")], "xi": [1], "captain": 1}],
        "whatif": {"bboost": {"24": {"value": 6.0, "others": {
            "3xc": {"before": [24, 6.0], "after": [26, 5.5]}}}}},
        "baseline": [],
    }


def test_render_chips_sections():
    html = render_chips(plan(), "ok", NOW)
    order = [html.index(t) for t in ("Your chips", "Season calendar", "Wildcard planner",
                                     "Free Hit planner")]
    assert order == sorted(order)
    assert "your call" in html and html.count("Unvalidated") >= 1
    assert 'class="wk far' in html and "DGW ARS, CHE" in html and "BGW MCI" in html
    assert "Weeks after GW20 are rough: fixtures and form will change." in html
    assert "Your squad comes back the week after, so the gain is that week's only." in html
    assert "Saka" in html and "+3.2" in html and 'href="?page=decision"' in html


def test_render_chips_missing_and_stale():
    assert "No chip plan yet. It is worked out after the next data refresh." in render_chips(
        None, "missing", NOW)
    html = render_chips(plan(), "stale", NOW)
    assert "older than the latest data. It refreshes after the next snapshot." in html


def test_render_chips_no_chips_left():
    p = plan()
    p["chips"][1]["used_gw"] = 22
    p["wildcard"], p["freehit"], p["whatif"] = None, [], {}
    for w in p["weeks"]:
        w["values"] = {}
    assert "No chips left this season." in render_chips(p, "ok", NOW)


def test_render_whatif_shows_before_after():
    html = render_whatif(plan(), "bboost", 24)
    assert "GW24" in html and "GW26" in html and "+5.5" in html and "Unvalidated" in html


def test_wildcard_outs_labelled_against_future_squad():
    html = render_chips(plan(), "ok", NOW)     # wildcard GW20, plan from GW15
    assert "vs the squad you'd have by GW20" in html


def test_wildcard_card_last_gw_no_next():
    p = plan()
    p["wildcard"].update(gw=38, gain_next=None, cost_of_waiting=None)
    html = render_chips(p, "ok", NOW)
    assert "GW39" not in html and "Last gameweek: no later week to wait for" in html


def test_freehit_card_only_freehit_used():
    p = plan()                                  # Bench Boost still held
    p["chips"] += [{"chip": "freehit", "name": "Free Hit", "window": [20, 38], "used_gw": 22}]
    p["meta"]["gw"], p["freehit"] = 23, []
    html = render_chips(p, "ok", NOW)
    assert "No Free Hit left this season." in html
    assert "No week where a Free Hit beats your team" not in html
    p["chips"][-1]["used_gw"] = None
    assert "No week where a Free Hit beats your team." in render_chips(p, "ok", NOW)


def test_far_rows_keep_gw_cell_opaque():
    from app.render import _css
    assert ".fl .cal tr.far td:not(.gwc){opacity:.55}" in _css
    assert ".fl .cal tr.far td{opacity" not in _css
