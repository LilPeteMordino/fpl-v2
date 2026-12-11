"""Step 6 pages (Fixtures, My Team, Explorer, player, Track Record) in the Floodlight look. Pure."""
from __future__ import annotations

from datetime import date
from urllib.parse import urlencode

from app.render import _css, _env, _fmt, _parse
from app.chips_view import NAMES
from app.svg import line_chart, sparkline
from engine.pages.explore import explore


def _made(doc: dict | None) -> str | None:
    return _fmt(_parse(doc["meta"]["created_at"])) if doc else None


def render_fixtures(board: dict | None, status: str, view: str = "att", sort: str = "run") -> str:
    view = view if view in ("att", "def") else "att"
    sort = sort if sort in ("run", "name") else "run"
    teams = list((board or {}).get("grid", {}).get("teams", []))
    key = "att_run" if view == "att" else "dfn_run"
    teams.sort(key=(lambda t: t["short"]) if sort == "name" else (lambda t: -t[key]))
    return _env.get_template("fixtures.html.j2").render(
        css=_css, board=board, status=status, view=view, sort=sort, teams=teams,
        made=_made(board), page="fixtures")


def render_team(board: dict | None, status: str) -> str:
    return _env.get_template("team.html.j2").render(
        css=_css, board=board, status=status, team=(board or {}).get("team"),
        made=_made(board), page="team")


EXPLORER_COLS = [("name", "Player"), ("price", "Price"), ("own", "Owned"), ("xp1", "xPts"),
                 ("xp5", "xPts 5"), ("xmins", "xMins"), ("form5", "Last 5"), ("", "Last GW"),
                 ("season_pts", "Season"), ("", "Trend")]


def render_explorer(board: dict | None, status: str, params) -> str:
    rows_all = (board or {}).get("players") or []
    rows, st = explore(rows_all, params)
    done = board["meta"].get("results_gw") if board else None

    def link(**change) -> str:
        q = {k: st[k] for k in ("sort", "order", "pos", "team", "max", "q", "avail") if st[k]}
        if "sort" in change:
            same = change["sort"] == st["sort"]
            q["order"] = ("asc" if st["order"] == "desc" else "desc") if same else (
                "asc" if change["sort"] == "name" else "desc")
        q.update(change)
        return "?" + urlencode({"page": "explorer", **q})

    return _env.get_template("explorer.html.j2").render(
        css=_css, board=board, status=status, rows=rows, st=st, link=link, spark=sparkline,
        cols=[(k, f"GW{done}" if done and c == "Last GW" else c) for k, c in EXPLORER_COLS],
        waiting=done and done < board["meta"]["gw"] - 1, teams=sorted({r["team"] for r in rows_all}), made=_made(board),
        page="explorer")


def render_player(detail: dict | None, status: str) -> str:
    return _env.get_template("player.html.j2").render(
        css=_css, d=detail, status=status, spark=sparkline, page="explorer")


CHART_LINES = {"you": "You", "model": "Model", "B1_do_nothing": "Do nothing",
               "B2_ppg_x_starts": "PPG baseline", "B3_last3_chaser": "Last-3 chaser"}


def _ahead_of_average(track: dict) -> dict[str, list]:
    """Running points ahead of FPL's average, so lines that all climb can be told apart."""
    by = {x["key"]: x["points"] for x in track["lines"]}
    out = {}
    for key, label in CHART_LINES.items():
        run, pts = 0.0, []
        for v, a in zip(by[key], by["avg"]):
            if v is None or a is None:
                pts.append(None)
                continue
            run += v - a
            pts.append(run)
        out[label] = pts
    return out


def _rank_fmt(v: float) -> str:
    return f"{v / 1e6:.1f}m" if v >= 1e6 else f"{v / 1e3:.0f}k"


def render_track(track: dict | None, status: str) -> str:
    charts = {}
    if track:
        shade = track["replay_gws"][-1] if track["replay_gws"] else None
        ahead = _ahead_of_average(track)
        for size, w, h in (("wide", 1100, 320), ("phone", 340, 300)):
            charts[size] = {
                "points": line_chart(ahead, track["gws"], shade, w, h, fmt=lambda v: f"{v:+g}" if v else "0",
                                     alt="Running points ahead of the FPL average, by gameweek"),
                "rank": line_chart({"You": track["rank"]}, track["gws"], None, w, 220,
                                   fmt=_rank_fmt, invert=True,
                                   alt="Your overall rank by gameweek")}
    since = (track or {}).get("meta", {}).get("fixtures_from")
    since = f"{date.fromisoformat(since):%d %b}".lstrip("0") if since else None
    return _env.get_template("track.html.j2").render(
        fixtures_from=since,
        css=_css, t=track, status=status, charts=charts, names=NAMES, made=_made(track),
        page="track")
