"""Step 6 page renderers: board/track file -> HTML. Pure."""
import re
from datetime import datetime, timezone

import pytest

pytest.importorskip("jinja2")
from app.pages_view import render_fixtures  # noqa: E402

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
SHORTS = ["ARS", "AVL", "BHA", "BUR"]


def cell(gw, i, t):
    if t == 1 and gw == 17:
        return {"gw": gw, "opps": [], "att": None, "dfn": None, "att_band": None,
                "dfn_band": None, "double": False}
    opps = [{"short": SHORTS[(i + 1) % 4], "home": gw % 2 == 0}]
    if t == 2 and gw == 16:
        opps.append({"short": SHORTS[(i + 2) % 4], "home": False})
    return {"gw": gw, "opps": opps, "att": 1.0 + t / 10, "dfn": 1.2, "att_band": 1 + t,
            "dfn_band": 4 - t, "double": len(opps) > 1}


def board():
    teams = []
    for t, s in enumerate(SHORTS):
        teams.append({"id": t + 1, "short": s, "name": s.title(), "att_run": 5.0 + t,
                      "dfn_run": 3.0 - t / 2,
                      "cells": [cell(g, t, t) for g in range(15, 21)]})
    rows = []
    for i in range(1, 121):
        rows.append({"id": i, "name": f"Player{i}", "team": SHORTS[i % 4], "team_id": i % 4 + 1,
                     "pos": ["GK", "DEF", "MID", "FWD"][i % 4], "price": 40 + i % 90,
                     "own": i / 10, "status": "a" if i % 7 else "i", "news": "",
                     "xp1": i / 20, "xp5": i / 4, "xmins": 85.0, "mins_label": "nailed",
                     "form5": i % 30, "season_pts": i, "last_pts": i % 12,
                     "spark": [1, 5, 2, 8], "d_price": 1 if i % 5 == 0 else 0,
                     "d_own": -0.4 if i % 3 == 0 else 0.0, "d_xp5": 0.8 if i % 2 else None,
                     "d_pts": 2, "avail": bool(i % 7)})
    return {"schema": 1,
            "meta": {"season": "2026-27", "gw": 15, "snapshot_ts": "20261212T1200Z",
                     "created_at": "2026-12-12T12:00:00+00:00", "model_version": "abc+def",
                     "run_seconds": 1.2},
            "grid": {"gws": list(range(15, 21)), "teams": teams}, "players": rows,
            "team": None}


def nav_links(html):
    nav = html[html.index('<nav class="nav"'):html.index("</nav>")]
    return re.findall(r"<a ", nav), re.findall(r'class="on"', nav)


def test_nav_on_every_page():
    from app.chips_view import render_chips
    from app.render import render
    pages = [render_fixtures(board(), "ok"), render_chips(None, "missing", NOW)]
    for html in pages:
        links, on = nav_links(html)
        assert len(links) == 6 and len(on) == 1
    for label in ("Decision", "My Team", "Explorer", "Fixtures", "Chips", "Track Record"):
        assert label in pages[0]
    assert render is not None


def test_fixtures_render_switch():
    html = render_fixtures(board(), "ok", view="def")
    assert re.search(r'class="on"[^>]*>Good to defend|Good to defend</a>', html)
    sw = html[html.index('class="switch"'):]
    assert 'class="on" href="?page=fixtures&amp;view=def' in sw
    assert "b4" in html and "b1" in html            # dfn bands of team 0 and team 3


def test_fixtures_sorted_by_run():
    html = render_fixtures(board(), "ok")
    first = re.search(r'<td class="tm">.*?<span class="pname">(\w+)</span>', html, re.S).group(1)
    assert first == "BUR"                            # highest att_run
    html = render_fixtures(board(), "ok", view="def")
    first = re.search(r'<td class="tm">.*?<span class="pname">(\w+)</span>', html, re.S).group(1)
    assert first == "ARS"                            # highest dfn_run (expected clean sheets)
    html = render_fixtures(board(), "ok", sort="name")
    first = re.search(r'<td class="tm">.*?<span class="pname">(\w+)</span>', html, re.S).group(1)
    assert first == "ARS"


def test_fixtures_blank_double_and_junk_params():
    html = render_fixtures(board(), "ok", view="evil", sort="evil")
    assert 'class="blank"' in html and 'class="dbl"' in html
    assert "Good to attack" in html


def test_fixtures_missing_and_stale_banners():
    assert "No fixture data yet" in render_fixtures(None, "missing")
    assert "older than the latest data" in render_fixtures(board(), "stale")
