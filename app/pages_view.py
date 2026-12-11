"""Step 6 pages (Fixtures, My Team, Explorer, player, Track Record) in the Floodlight look. Pure."""
from __future__ import annotations

from app.render import _css, _env, _fmt, _parse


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
