"""FPL v2 Decision Screen (Step 3).   streamlit run app/streamlit_app.py"""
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

from app.data import load_decision, newest_snapshot_ts  # noqa: E402
from app.render import render  # noqa: E402
from engine.config import load_config  # noqa: E402
from engine.freshness import status  # noqa: E402
from engine.store.snapshots import latest_table, read_manifest  # noqa: E402

st.set_page_config(page_title="FPL v2 · Decision", page_icon="⚽", layout="wide",
                   initial_sidebar_state="collapsed")
st.html("""<style>
header[data-testid="stHeader"], footer, #MainMenu, [data-testid="stToolbar"],
[data-testid="stSidebar"], [data-testid="stDecoration"] {display:none !important}
.stApp, [data-testid="stAppViewContainer"] {background:#0B1020}
.block-container, [data-testid="stMainBlockContainer"] {padding:0 !important; max-width:100% !important}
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


def main() -> None:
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
        st.html(f"""<div style="font-family:Inter,sans-serif;background:#0B1020;color:#E8ECF4;
min-height:100vh;padding:40px 24px"><div style="max-width:640px;margin:0 auto;background:#141B2E;
border:1px solid #6B4A1C;border-radius:16px;padding:24px"><div style="font-weight:600;font-size:18px">
The Decision Screen couldn't load</div><div style="color:#C9D1E3;margin-top:8px;font-size:14px">
{escape(type(exc).__name__)}: {escape(str(exc))}</div></div></div>""")


main()
