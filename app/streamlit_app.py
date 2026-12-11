"""FPL v2: Decision Screen (Step 3), Chips (Step 5) and the Step 6 pages.   streamlit run app/streamlit_app.py

?page=chips|fixtures|team|explorer|player|track picks a page; anything else is the
Decision Screen."""
from __future__ import annotations

import os
import sys
from datetime import datetime, timezone
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from app.chips_view import NAMES, render_chips, render_whatif  # noqa: E402
from app.data import (load_board, load_decision, load_plan, load_track,  # noqa: E402
                      newest_snapshot_ts)
from app.pages_view import (render_explorer, render_fixtures, render_player,  # noqa: E402
                            render_team, render_track)
from app.render import render  # noqa: E402
from engine.config import load_config  # noqa: E402
from engine.freshness import status  # noqa: E402
from engine.pages.players import player_detail  # noqa: E402
from engine.store.snapshots import latest_table, player_history, read_manifest  # noqa: E402

st.set_page_config(page_title="FPL v2", page_icon="⚽", layout="wide",
                   initial_sidebar_state="collapsed")
st.html("""<style>
header[data-testid="stHeader"], #MainMenu, [data-testid="stToolbar"],
[data-testid="stSidebar"], [data-testid="stDecoration"] {display:none !important}
.stApp, [data-testid="stAppViewContainer"] {background:#0B1020}
.block-container, [data-testid="stMainBlockContainer"] {padding:0 !important; max-width:100% !important}
[data-testid="stHorizontalBlock"] {max-width:1200px; margin:0 auto !important; padding:0 24px; gap:12px}
[data-testid="stSelectbox"] label p {font:600 11px Inter,sans-serif !important; letter-spacing:.12em;
  text-transform:uppercase; color:#9BA5BD !important}
[data-testid="stSelectbox"] [data-baseweb="select"] > div {background:#141B2E !important;
  border:1px solid #33405F !important; border-radius:12px !important; color:#E8ECF4 !important}
[data-testid="stSelectbox"] [data-baseweb="select"] * {color:#E8ECF4 !important}
[data-testid="stElementContainer"]:has(> [data-testid="stHtml"]) {margin:0 !important}
</style>""")


def data_root() -> Path:
    env = os.environ.get("FPL_DATA_ROOT")
    if env:
        return Path(env)
    p = Path(load_config(ROOT / "config.toml").data_root)
    return p if p.is_absolute() else ROOT / p


@st.cache_data(show_spinner=False)
def cached_decision(root: str, snapshot_ts: str, live_key: str) -> tuple[dict, bool]:
    # keyed by the newest snapshot (and the file's mtime), so new data is picked up
    return load_decision(Path(root), datetime.now(timezone.utc))


def _error(what: str, exc: Exception) -> None:
    st.html(f"""<div style="font-family:Inter,sans-serif;background:#0B1020;color:#E8ECF4;
min-height:100vh;padding:40px 24px"><div style="max-width:640px;margin:0 auto;background:#141B2E;
border:1px solid #6B4A1C;border-radius:16px;padding:24px"><div style="font-weight:600;font-size:18px">
The {what} couldn't load</div><div style="color:#C9D1E3;margin-top:8px;font-size:14px">
{escape(type(exc).__name__)}: {escape(str(exc))}</div></div></div>""")


def chips_page() -> None:
    now = datetime.now(timezone.utc)
    try:
        plan, status = load_plan(data_root())
        st.html(render_chips(plan, status, now))
        whatif = (plan or {}).get("whatif") or {}
        if status == "missing" or not whatif:
            return
        chips = [c for c in NAMES if c in whatif]
        left, right = st.columns(2)
        chip = left.selectbox("What if I play", chips, format_func=NAMES.get)
        weeks = sorted(int(g) for g in whatif[chip])
        gw = right.selectbox("in gameweek", weeks, format_func=lambda g: f"GW{g}")
        st.html(render_whatif(plan, chip, gw))
    except Exception as exc:  # noqa: BLE001 - show the problem, never a blank page
        _error("Chips page", exc)


@st.cache_data(show_spinner=False)
def cached_board(root: str, mtime: str) -> tuple[dict | None, str]:
    return load_board(Path(root))


def board() -> tuple[dict | None, str]:
    root = data_root()
    f = root / "board" / "latest.json"
    return cached_board(str(root), f"{f.stat().st_mtime if f.exists() else 'none'}|"
                                   f"{newest_snapshot_ts(root)}")


def fixtures_page() -> None:
    try:
        b, status = board()
        q = st.query_params
        st.html(render_fixtures(b, status, q.get("view", "att"), q.get("sort", "run")))
    except Exception as exc:  # noqa: BLE001 - show the problem, never a blank page
        _error("Fixtures page", exc)


def team_page() -> None:
    try:
        st.html(render_team(*board()))
    except Exception as exc:  # noqa: BLE001 - show the problem, never a blank page
        _error("My Team page", exc)


def explorer_page() -> None:
    try:
        st.html(render_explorer(*board(), st.query_params.to_dict()))
    except Exception as exc:  # noqa: BLE001 - show the problem, never a blank page
        _error("Player Explorer", exc)


@st.cache_data(show_spinner=False)
def cached_history(root: str, snapshot_ts: str, season: str):
    return player_history(Path(root), season)


def player_page() -> None:
    try:
        b, status = board()
        detail = None
        pid = str(st.query_params.get("id", ""))
        if b and pid.isdigit():
            root = data_root()
            rows = {r["id"]: r for r in b["players"]}
            hist = cached_history(str(root), newest_snapshot_ts(root), b["meta"]["season"])
            detail = player_detail(int(pid), latest_table(root, "players"), hist, rows,
                                   b["grid"], latest_table(root, "teams"))
        st.html(render_player(detail, status))
    except Exception as exc:  # noqa: BLE001 - show the problem, never a blank page
        _error("player page", exc)


def track_page() -> None:
    try:
        st.html(render_track(*load_track(data_root())))
    except Exception as exc:  # noqa: BLE001 - show the problem, never a blank page
        _error("Track Record", exc)


PAGES = {"chips": chips_page, "fixtures": fixtures_page, "team": team_page,
         "explorer": explorer_page, "player": player_page, "track": track_page}


def main() -> None:
    page = PAGES.get(st.query_params.get("page", ""))
    if page:
        page()
        return
    now = datetime.now(timezone.utc)
    root = data_root()
    try:
        latest = root / "decisions" / "latest.json"
        mtime = str(latest.stat().st_mtime) if latest.exists() else "none"
        payload, live = cached_decision(str(root), newest_snapshot_ts(root), mtime)
        events = latest_table(root, "events").to_dict("records")
        fresh = status(now, read_manifest(root), events)
        st.html(render(payload, fresh, now, live_computed=live))
    except Exception as exc:  # noqa: BLE001 - show the problem, never a blank page
        _error("Decision Screen", exc)


main()
