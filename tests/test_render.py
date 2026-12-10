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
