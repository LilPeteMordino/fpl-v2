"""Floodlight renderer: payload -> HTML (Step 3)."""
import copy
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

pytest.importorskip("jinja2")
from app.render import countdown, render  # noqa: E402

PAYLOAD = json.loads((Path(__file__).parent / "golden" / "decision_gw15.json")
                     .read_text(encoding="utf-8"))
BEFORE = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)
FRESH = {"age_hours": 4.6, "last_ts": "20261210T1025Z"}


def test_countdown():
    assert countdown("2026-12-12T13:30:00Z", BEFORE) == "1d 22h 30m"
    assert countdown("2026-12-12T13:30:00Z", datetime(2026, 12, 12, 12, 45, tzinfo=timezone.utc)) == "45m"
    assert countdown("2026-12-12T13:30:00Z", datetime(2026, 12, 13, tzinfo=timezone.utc)) == "passed"


def test_render_contains_core_blocks():
    html = render(PAYLOAD, FRESH, BEFORE)
    assert PAYLOAD["summary"]["headline"].split(".")[0] in html
    assert "1d 22h 30m" in html and "Bench, in order" in html
    for x in PAYLOAD["xi"]:
        assert x["name"] in html
    assert html.count("<details") >= len(PAYLOAD["transfers"]) + 1
    assert "{{" not in html and "{%" not in html
    assert "Already made these? You're done." in html


def test_render_escapes_names():
    p = copy.deepcopy(PAYLOAD)
    p["xi"][0]["name"] = "<b>x</b>"
    html = render(p, FRESH, BEFORE)
    assert "&lt;b&gt;x&lt;/b&gt;" in html and "<b>x</b>" not in html
    assert "Groß" in html and "Muharemović" in html


def test_render_no_transfers():
    p = copy.deepcopy(PAYLOAD)
    p["transfers"] = []
    p["summary"].update(n_transfers=0, headline="No transfers. Captain Haaland.", ft_after=5)
    html = render(p, FRESH, BEFORE)
    assert "No transfers." in html and "Captain Haaland." in html
    assert "Save your free transfer" in html and "5 banked next week" in html


def test_render_states():
    assert "Data is 30h old" in render(PAYLOAD, {**FRESH, "age_hours": 30}, BEFORE)
    after = render(PAYLOAD, FRESH, datetime(2026, 12, 13, tzinfo=timezone.utc))
    assert "deadline passed" in after
    assert "worked out live" in render(PAYLOAD, FRESH, BEFORE, live_computed=True)
    assert "worked out live" not in render(PAYLOAD, FRESH, BEFORE)


def test_render_hero_uses_card_gains_and_no_vc_label():
    html = render(PAYLOAD, FRESH, BEFORE)
    assert f"{PAYLOAD['summary']['gain_points']:+.1f} points" in html
    assert "(VC)" not in html


def test_render_survives_st_html_sanitiser():
    # st.html strips <link> and <svg>: fonts must load from the <style>, arrows must be text
    html = render(PAYLOAD, FRESH, BEFORE)
    assert "<svg" not in html and "<link" not in html
    assert "@import url('https://fonts.googleapis.com/css2?family=Inter" in html
    assert "→" in html


V2 = json.loads((Path(__file__).parent / "golden" / "decision_gw15_v2.json")
                .read_text(encoding="utf-8"))


def test_render_v2_rank_blocks():
    html = render(V2, FRESH, BEFORE)
    for s in ("Protect", "Chase", "Recommended", "Unvalidated", "near you", "top 10k",
              "Differentials worth a look", "captain model: 70% right last GW",
              "1000 + 1000 managers"):
        assert s in html, s
    assert "Ownership (EO) and Protect/Chase arrive in Step 4" not in html
    assert V2["captain"]["chase"]["name"] in html


def test_rank_change_formats():
    from app.render import rank_change
    assert rank_change(120000.0) == "+120k"
    assert rank_change(-40000.0) == "−40k"
    assert rank_change(0.0) == "±0"
    assert rank_change(1_250_000.0) == "+1.25M"
    assert rank_change(-500.0) == "−1k"


def test_render_v2_escapes_differential_name():
    p = copy.deepcopy(V2)
    p["differentials"][0]["name"] = "<b>x</b>"
    html = render(p, FRESH, BEFORE)
    assert "<b>x</b>" not in html and "&lt;b&gt;x&lt;/b&gt;" in html


def test_render_v2_no_chase():
    p = copy.deepcopy(V2)
    p["captain"]["chase"] = None
    assert "No real chase option this week" in render(p, FRESH, BEFORE)


def test_render_v2_without_sample():
    p = copy.deepcopy(V2)
    p["ownership"] = None
    p["differentials"] = []
    for k in ("protect", "chase", "recommended"):
        p["captain"].pop(k)
    html = render(p, FRESH, BEFORE)
    assert "ownership sample is taken about an hour after each deadline" in html
    assert "Protect" not in html and "Differentials worth a look" not in html


def test_render_v1_still_works():
    html = render(PAYLOAD, FRESH, BEFORE)
    assert "Protect" not in html and PAYLOAD["captain"]["name"] in html


def _rank_unknown():
    p = copy.deepcopy(V2)
    p["ownership"]["n_near"] = 0
    p["differentials"] = []
    for k in ("protect", "chase", "recommended"):
        p["captain"].pop(k)
    for x in p["xi"] + p["bench"] + [t[s] for t in p["transfers"] for s in ("in", "out")]:
        x["eo_near"] = None
    return p


def test_render_rank_unknown_shows_top_eo_and_says_why():
    html = render(_rank_unknown(), FRESH, BEFORE)
    assert "% top 10k" in html
    assert "needs your overall rank" in html
    assert "Ownership sample arrives" not in html
    assert "No differential clears the bar" not in html


def test_render_no_sample_copy_makes_no_wrong_gw_claim():
    p = copy.deepcopy(V2)
    p["ownership"] = None
    p["differentials"] = []
    for k in ("protect", "chase", "recommended"):
        p["captain"].pop(k)
    html = render(p, FRESH, BEFORE)
    assert "The ownership sample is taken about an hour after each deadline" in html


def test_render_chip_tile_links_to_planner():
    p = copy.deepcopy(PAYLOAD)
    p["chip"] = {"state": "none_left", "text": "None this week.",
                 "best": [{"chip": "bboost", "name": "Bench Boost", "gw": 26, "value": 9.1}]}
    html = render(p, FRESH, BEFORE)
    assert 'href="?page=chips"' in html
    assert "Best weeks left, on your current squad" in html
    assert 'Bench Boost · <span class="num">GW26</span> · <span class="num">+9.1</span>' in html


def test_render_alert_tag_and_escape():
    p = copy.deepcopy(PAYLOAD)
    p["alerts"] = [{"level": "info", "text": "Your note on X: <i>hi</i>"},
                   {"level": "warn", "tag": "unvalidated", "text": "Y likely to fall in price."}]
    html = render(p, FRESH, BEFORE)
    assert "&lt;i&gt;hi&lt;/i&gt;" in html
    block = html[html.index(">Alerts<"):html.index("Y likely to fall") + 200]
    assert block.count("Unvalidated") == 1
    assert block.index("Unvalidated") > block.index("Y likely to fall")


def test_decision_page_shows_moves_made():
    assert "Transfers already made" not in render(PAYLOAD, FRESH, BEFORE)
    p = copy.deepcopy(PAYLOAD)
    t = p["transfers"][0]
    p["made"] = [{"out": t["out"], "in": t["in"]}]
    p["summary"].update(made=1, made_hits=1)
    html = render(p, FRESH, BEFORE)
    assert "Transfers already made" in html and t["out"]["name"] in html
    assert "−4" in html
