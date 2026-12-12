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


# ---------------------------------------------------------------- My Team
def card(i, pos, **over):
    c = {"id": i, "name": f"Mine{i}", "team": "ARS", "pos": pos, "price": 55, "xp1": 4.0 + i / 10,
         "xp5": 20.0 + i, "xmins": 82.0, "mins_label": "nailed", "status": "a", "news": "",
         "sell": False, "eo_near": None, "eo_top": None, "rank_pos": 5, "spark": [],
         "reason": f"#5 xPts at {pos}. Next: ARS, bur, WOL. 82 xMins.",
         "next5": [cell(g, 0, 0) for g in range(15, 20)]}
    c.update(over)
    return c


def with_team(**over):
    b = board()
    b["team"] = {"xi": {"GK": [card(1, "GK")], "DEF": [card(i, "DEF") for i in range(2, 6)],
                        "MID": [card(i, "MID") for i in range(6, 10)],
                        "FWD": [card(10, "FWD"), card(11, "FWD", sell=True)]},
                 "bench": [card(12, "GK"), card(13, "DEF"), card(14, "MID"), card(15, "MID")],
                 "notes": [], "eo_available": False}
    b["team"].update(over)
    return b


def test_team_render_rows():
    from app.pages_view import render_team
    html = render_team(with_team(), "ok")
    for i in range(1, 16):
        assert f"Mine{i}<" in html
    assert html.count('class="mini ') == 15 * 5
    assert "nailed" in html and "5.0" in html            # xp1 of Mine10
    assert html.count("—") >= 15                          # no EO sample
    links, on = nav_links(html)
    assert len(links) == 6 and len(on) == 1


def test_team_sell_badge():
    from app.pages_view import render_team
    html = render_team(with_team(), "ok")
    assert len(re.findall(r'class="pcard sell"', html)) == 1
    seg = html[html.index('class="pcard sell"'):]
    assert "Mine11" in seg[:600]


def test_team_notes_banner():
    from app.pages_view import render_team
    note = "last GW was a Free Hit: picks shown are the Free Hit team, not yours"
    html = render_team(with_team(notes=[note]), "ok")
    assert f'<div class="banner">{note}' in html


def test_team_no_eo_text():
    from app.pages_view import render_team
    assert "EO appears after the first ownership sample" in render_team(with_team(), "ok")
    html = render_team(with_team(eo_available=True), "ok")
    assert "EO appears after" not in html


def test_team_missing():
    from app.pages_view import render_team
    assert "No team data yet" in render_team(None, "missing")


# ---------------------------------------------------------------- Explorer
def svg_of(img):
    import base64
    return base64.b64decode(re.search(r"base64,([^\"]+)", img).group(1)).decode("utf-8")


def test_sparkline_points_and_empty():
    from app.svg import sparkline
    img = sparkline([1, 5, 2, 8])
    assert img.startswith("<img") and 'width="64"' in img and "1, 5, 2, 8" in img
    assert svg_of(img).startswith("<svg xmlns=") and "polyline" in svg_of(img)
    assert "polyline" not in svg_of(sparkline([])) and "polyline" not in svg_of(sparkline([3]))
    assert svg_of(sparkline([4, 4, 4])).count("polyline") == 1     # flat: no divide by zero


def test_no_markup_the_sanitiser_strips():
    """st.html drops inline <svg>, and form fields named like form properties (e.g. dir)."""
    from app.pages_view import render_explorer
    html = render_explorer(board(), "ok", {"order": "asc"})
    assert "<svg" not in html and 'name="dir"' not in html and 'name="order"' in html


def test_explorer_render():
    from app.pages_view import render_explorer
    html = render_explorer(board(), "ok", {"pos": "DEF", "max": "8.0"})
    rows = re.findall(r'<tr class="pr">', html)
    assert len(rows) == 17                                  # DEF priced 8.0 or less
    assert '?page=player&amp;id=' in html
    head = html[html.index("<th"):html.index("</tr>")]
    assert "pos=DEF" in head and "max=8" in head           # header links keep the filters
    assert 'class="up"' in html or 'class="down"' in html
    assert "<form" in html and 'name="page" value="explorer"' in html


def test_explorer_show_more_and_empty():
    from app.pages_view import render_explorer
    html = render_explorer(board(), "ok", {})
    assert "show more" in html and "n=100" in html
    assert "No players match" in render_explorer(board(), "ok", {"q": "zzz"})
    assert "No player data yet" in render_explorer(None, "missing", {})


# ---------------------------------------------------------------- player page
def detail():
    row = next(r for r in board()["players"] if r["id"] == 1)
    hist = [{"gw": g, "opp": "BUR" if g % 2 else "avl", "home": bool(g % 2), "mins": 90,
             "pts": g, "xg": 0.3, "xa": 0.1, "xgi": 0.4, "price": 60 + g, "own": 1000 * g}
            for g in range(1, 15)]
    groups = ["Price and ownership", "Season", "Per 90", "Set pieces", "Status"]
    return {"row": row, "fields": {g: [("Label", "Value")] for g in groups}, "history": hist,
            "sparks": {k: [h[k] for h in hist] for k in ("pts", "mins", "xgi", "price")},
            "fixtures": [cell(g, 0, 0) for g in range(15, 21)]}


def test_player_render_groups_and_history():
    from app.pages_view import render_player
    html = render_player(detail(), "ok")
    for g in ("Price and ownership", "Season", "Per 90", "Set pieces", "Status"):
        assert g in html
    assert len(re.findall(r'<tr class="hr">', html)) == 14
    assert html.count('class="spark"') == 4
    assert html.index(">GW14<") < html.index(">GW1<")           # newest first
    links, on = nav_links(html)
    assert len(links) == 6 and "Explorer" in html


def test_player_not_found():
    from app.pages_view import render_player
    html = render_player(None, "ok")
    assert "Player not found" in html and 'href="?page=explorer"' in html


# ---------------------------------------------------------------- Track Record
def track_doc(live=True):
    from tests.test_pages_track import build
    t = build() if live else build(live_from=None, advice={})
    t["meta"].update(created_at="2026-12-14T10:00:00+00:00", snapshot_ts="x", run_seconds=28.0)
    return t


def test_line_chart_none_breaks():
    from app.svg import line_chart
    img = line_chart({"You": [1, 2, None, 4, 5], "Model": [2, 3, 4, 5, 6]}, [1, 2, 3, 4, 5], 2)
    svg = svg_of(img)
    assert svg.count("<polyline") == 3                  # the gap splits one line in two
    assert "replay" in svg and "You" in svg and "Model" in svg
    assert "<svg" not in img


def test_track_render_lines_and_replay_label():
    from app.pages_view import render_track
    html = render_track(track_doc(), "ok")
    for name in ("You", "Model's own team", "Advice on your squad", "Do nothing",
                 "PPG baseline", "Last-3 chaser", "Overall average"):
        assert name.replace("'", "&#39;") in html or name in html
    assert html.count('class="replay"') >= 14 and "abc+def" in html
    links, on = nav_links(html)
    assert len(links) == 6 and "Track Record" in html


def test_track_advice_same_weeks_text():
    from app.pages_view import render_track
    html = render_track(track_doc(), "ok")
    assert "from GW15" in html and "you 131" in html
    none = render_track(track_doc(live=False), "ok")
    assert "starts with the first logged gameweek" in none


def test_track_missing_banner():
    from app.pages_view import render_track
    assert "No track record yet" in render_track(None, "missing")


def test_track_words_are_accurate():
    from app.pages_view import render_track
    html = render_track(track_doc(), "ok")
    assert "Your own points are real" in html
    assert "who captained their highest-projected player" in html
    assert html.count('class="src-p') == 7                   # sources shown on phones too
    svg = svg_of(re.search(r'<img class="chart"[^>]+>', html).group(0))
    assert ">+0<" not in svg


def test_explorer_names_the_results_week():
    b = board()
    b["meta"].update(gw=16, results_gw=14)
    from app.pages_view import render_explorer
    html = render_explorer(b, "ok", {})
    assert ">GW14<" in html and "Last GW" not in html
    assert "GW15 results are not in yet" in html
    b["meta"]["results_gw"] = 15
    assert "results are not in yet" not in render_explorer(b, "ok", {})


def test_track_says_where_fixtures_come_from():
    from app.pages_view import render_track
    t = track_doc()
    t["meta"]["fixtures_from"] = "2026-12-09"
    html = render_track(t, "ok")
    assert "9 Dec" in html and "fixture list" in html


def test_availability_note_on_player_and_explorer():
    from app.pages_view import render_explorer, render_player
    d = detail()
    assert "parent club" not in render_player(d, "ok")           # an older board: no key
    d["row"] = {**d["row"], "news": "Knock", "avail_note": "GW16: can't face his <parent> club"}
    html = render_player(d, "ok")
    assert "Knock" in html and "&lt;parent&gt;" in html
    b = board()
    for r in b["players"]:
        r["avail"] = True
    assert 'class="inj"' not in render_explorer(b, "ok", {})
    b["players"][-1]["avail_note"] = "GW16: your note"
    html = render_explorer(b, "ok", {"q": b["players"][-1]["name"]})
    assert 'title="GW16: your note"' in html and 'class="inj"' not in html   # fit: no red dot
