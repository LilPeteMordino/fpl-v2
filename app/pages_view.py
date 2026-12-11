"""Step 6 pages (Fixtures, My Team, Explorer, player, Track Record) in the Floodlight look. Pure."""
from __future__ import annotations

from urllib.parse import urlencode

from app.render import _css, _env, _fmt, _parse
from app.svg import sparkline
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
        cols=EXPLORER_COLS, teams=sorted({r["team"] for r in rows_all}), made=_made(board),
        page="explorer")


def render_player(detail: dict | None, status: str) -> str:
    return _env.get_template("player.html.j2").render(
        css=_css, d=detail, status=status, spark=sparkline, page="explorer")
