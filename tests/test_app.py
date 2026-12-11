"""The Streamlit app: reads the decision file, falls back to working it out live."""
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

DATA = Path(__file__).resolve().parent.parent / "data"
NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
APP = Path(__file__).resolve().parent.parent / "app" / "streamlit_app.py"


@pytest.fixture
def root(tmp_path):
    if not (DATA / "manifest.jsonl").exists():
        pytest.skip("no snapshot data")
    for p in ("tables", "manifest.jsonl"):
        src = DATA / p
        (shutil.copytree if src.is_dir() else shutil.copy)(src, tmp_path / p)
    return tmp_path


@pytest.mark.slow
def test_load_decision_prefers_file(root):
    from app.data import load_decision
    from jobs.decide import write_decision
    write_decision(root, NOW, log=lambda *_: None)
    payload, live = load_decision(root, NOW)
    assert live is False and payload["schema"] == 2


@pytest.mark.slow
@pytest.mark.parametrize("breakage", ["missing", "not_json", "old_schema", "old_snapshot"])
def test_load_decision_fallbacks(root, breakage):
    from app.data import load_decision
    from jobs.decide import write_decision
    latest = root / "decisions" / "latest.json"
    if breakage != "missing":
        write_decision(root, NOW, log=lambda *_: None)
        p = json.loads(latest.read_text(encoding="utf-8"))
        if breakage == "not_json":
            latest.write_text("{not json", encoding="utf-8")
        elif breakage == "old_schema":
            p["schema"] = 0
            latest.write_text(json.dumps(p), encoding="utf-8")
        else:
            p["meta"]["snapshot_ts"] = "20261201T0600Z"
            latest.write_text(json.dumps(p), encoding="utf-8")
    payload, live = load_decision(root, NOW)
    assert live is True and payload["schema"] == 2 and len(payload["xi"]) == 11


@pytest.mark.slow
def test_app_runs(root, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from jobs.decide import write_decision
    write_decision(root, NOW, log=lambda *_: None)
    monkeypatch.setenv("FPL_DATA_ROOT", str(root))
    at = AppTest.from_file(str(APP)).run(timeout=60)
    assert not at.exception
    page = "".join(e.proto.body for e in at.get("html"))
    assert "couldn't load" not in page
    assert "Captain" in page and "Bench, in order" in page


def test_chrome_css_does_not_hide_page_footer():
    import re
    src = APP.read_text(encoding="utf-8")
    style = src[src.index("<style>"):src.index("</style>")]
    # a bare `footer` selector would also hide the screen's own footer (notes, model line)
    assert not re.search(r"(^|[\s,])footer\s*[,{]", style)


@pytest.mark.slow
def test_load_decision_accepts_v1_file(root):
    from app.data import load_decision
    from jobs.decide import write_decision
    latest = root / "decisions" / "latest.json"
    write_decision(root, NOW, log=lambda *_: None)
    p = json.loads(latest.read_text(encoding="utf-8"))
    p["schema"] = 1
    for k in ("ownership", "differentials"):
        p.pop(k)
    latest.write_text(json.dumps(p), encoding="utf-8")
    payload, live = load_decision(root, NOW)
    assert live is False and payload["schema"] == 1


def test_load_plan_status(root):
    from app.data import load_plan
    assert load_plan(root)[1] == "missing"
    from engine.store.snapshots import read_manifest
    ts = read_manifest(root)[-1].ts
    (root / "chips").mkdir()
    latest = root / "chips" / "latest.json"
    latest.write_text(json.dumps({"schema": 1, "meta": {"snapshot_ts": "20261201T0600Z"}}),
                      encoding="utf-8")
    assert load_plan(root)[1] == "stale"
    latest.write_text(json.dumps({"schema": 1, "meta": {"snapshot_ts": ts}}), encoding="utf-8")
    plan, status = load_plan(root)
    assert status == "ok" and plan["schema"] == 1
    latest.write_text("{bad", encoding="utf-8")
    assert load_plan(root) == (None, "missing")


@pytest.mark.slow
def test_app_chips_page_runs(root, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from jobs.chips import write_plan
    write_plan(root, NOW, log=lambda *_: None)
    monkeypatch.setenv("FPL_DATA_ROOT", str(root))
    at = AppTest.from_file(str(APP))
    at.query_params["page"] = "chips"
    at.run(timeout=60)
    assert not at.exception
    page = "".join(e.proto.body for e in at.get("html"))
    assert "Season calendar" in page and "couldn't load" not in page
    assert len(at.selectbox) == 2


def test_load_board_status(root):
    from app.data import load_board
    assert load_board(root) == (None, "missing")
    from jobs.board import write_board
    write_board(root, NOW, log=lambda *_: None)
    board, status = load_board(root)
    assert status == "ok" and board["schema"] == 1


def test_app_fixtures_page_runs(root, monkeypatch):
    from streamlit.testing.v1 import AppTest
    from jobs.board import write_board
    write_board(root, NOW, log=lambda *_: None)
    monkeypatch.setenv("FPL_DATA_ROOT", str(root))
    at = AppTest.from_file(str(APP))
    at.query_params["page"] = "fixtures"
    at.query_params["view"] = "def"
    at.run(timeout=60)
    assert not at.exception
    page = "".join(e.proto.body for e in at.get("html"))
    assert "Good to defend" in page and "couldn't load" not in page and "ARS" in page


@pytest.mark.parametrize("pid,text", [("411", "Game by game"), ("999999", "Player not found"),
                                      ("abc", "Player not found")])
def test_app_player_page_runs(root, monkeypatch, pid, text):
    from streamlit.testing.v1 import AppTest
    from jobs.board import write_board
    write_board(root, NOW, log=lambda *_: None)
    monkeypatch.setenv("FPL_DATA_ROOT", str(root))
    at = AppTest.from_file(str(APP))
    at.query_params["page"] = "player"
    at.query_params["id"] = pid
    at.run(timeout=60)
    assert not at.exception
    page = "".join(e.proto.body for e in at.get("html"))
    assert text in page and "couldn't load" not in page


@pytest.mark.parametrize("page,text", [("team", "No team data yet"),
                                       ("explorer", "No player data yet"),
                                       ("track", "No track record yet")])
def test_app_pages_run_without_files(root, monkeypatch, page, text):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("FPL_DATA_ROOT", str(root))
    at = AppTest.from_file(str(APP))
    at.query_params["page"] = page
    at.run(timeout=60)
    assert not at.exception and text in "".join(e.proto.body for e in at.get("html"))


def test_load_track_stale_only_after_newer_gameweek(root):
    from app.data import load_track
    ts = [r.ts for r in __import__("engine.store.snapshots", fromlist=["x"]).read_manifest(root)
          if r.kind == "post_gw"][-1]
    f = root / "track" / "latest.json"
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps({"schema": 1, "meta": {"snapshot_ts": ts}}), encoding="utf-8")
    assert load_track(root)[1] == "ok"                 # newer daily snapshots don't matter
    f.write_text(json.dumps({"schema": 1, "meta": {"snapshot_ts": "20261201T0000Z"}}),
                 encoding="utf-8")
    assert load_track(root)[1] == "stale"


@pytest.mark.slow
def test_every_page_loads_under_two_seconds(root, monkeypatch):
    import time
    from streamlit.testing.v1 import AppTest
    from jobs.board import write_board
    from jobs.chips import write_plan
    from jobs.decide import write_decision
    from tests.test_pages_view import track_doc
    quiet = dict(log=lambda *_: None)
    write_decision(root, NOW, **quiet)
    write_plan(root, NOW, **quiet)
    write_board(root, NOW, **quiet)
    (root / "track").mkdir()
    (root / "track" / "latest.json").write_text(json.dumps(track_doc()), encoding="utf-8")
    monkeypatch.setenv("FPL_DATA_ROOT", str(root))
    AppTest.from_file(str(APP)).run(timeout=60)                 # imports, not page time
    took = {}
    for page in ("decision", "team", "explorer", "fixtures", "chips", "track", "player"):
        import streamlit as st
        st.cache_data.clear()
        at = AppTest.from_file(str(APP))
        at.query_params["page"] = page
        at.query_params["id"] = "411"
        t = time.perf_counter()
        at.run(timeout=60)
        took[page] = round(time.perf_counter() - t, 2)
        html = "".join(e.proto.body for e in at.get("html"))
        assert not at.exception and "couldn't load" not in html and "No " + page not in html
    print(f"\npage seconds: {took}")
    assert max(took.values()) < 2
