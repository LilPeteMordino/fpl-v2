"""End-to-end refresh against golden payloads (no network)."""
import copy
import sqlite3
from datetime import datetime, timezone

import pytest

from engine.config import Config
from engine.ingest.validate import SchemaError
from engine.store.snapshots import load_table, read_manifest
from jobs.refresh import run
from tests.conftest import load

NOW = datetime(2026, 12, 10, 6, 5, tzinfo=timezone.utc)


class FakeClient:
    def __init__(self, overrides=None):
        self.request_count = 0
        self.overrides = overrides or {}
        es = load("element_summary")
        self.es = es

    def get_json(self, path):
        self.request_count += 1
        if path in self.overrides:
            return self.overrides[path]
        if path.startswith("element-summary/"):
            pid = int(path.split("/")[1])
            s = copy.deepcopy(self.es)
            for h in s["history"]:
                h["element"] = pid
            return s
        name = {"bootstrap-static/": "bootstrap", "fixtures/": "fixtures",
                "entry/313412/": "entry", "entry/313412/history/": "history",
                "entry/313412/transfers/": "transfers",
                "entry/313412/event/14/picks/": "picks", "event/14/live/": "live"}[path]
        return load(name)


@pytest.fixture
def cfg(tmp_path):
    return Config(entry_id=313412, data_root=tmp_path)


def test_daily_writes_tables_no_raw(cfg, tmp_path):
    rec = run("daily", NOW, FakeClient(), cfg, log=lambda *_: None)
    assert rec.kind == "daily" and rec.gw == 14 and rec.next_gw == 15
    assert rec.raw == []
    assert {"players", "fixtures", "chips", "my_picks", "my_gw_history"} <= set(rec.tables)
    assert not (tmp_path / "raw").exists()
    conn = sqlite3.connect(tmp_path / "app.sqlite")
    assert conn.execute("select count(*) from my_results").fetchone()[0] == 14


def test_pre_deadline_keeps_raw(cfg, tmp_path):
    rec = run("pre_deadline", NOW, FakeClient(), cfg, log=lambda *_: None)
    assert any(p.endswith("bootstrap.json.gz") for p in rec.raw)
    assert (tmp_path / rec.raw[0]).exists()


def test_post_gw_backfills_then_only_gw_rows(cfg, tmp_path):
    first = run("post_gw", NOW, FakeClient(), cfg, gw=14, log=lambda *_: None)
    n_players = first.tables["players"]
    hist = load_table(tmp_path, "element_history")
    assert hist["round"].nunique() > 1  # full-season backfill
    assert "live" in first.tables
    later = NOW.replace(day=17)
    second = run("post_gw", later, FakeClient(), cfg, gw=14, log=lambda *_: None)
    assert second.tables["element_history"] <= n_players * 2  # GW rows only (doubles allowed)
    assert len(read_manifest(tmp_path)) == 2


def test_schema_change_stores_nothing(cfg, tmp_path):
    bad = load("bootstrap")
    for e in bad["elements"]:
        del e["now_cost"]
    with pytest.raises(SchemaError):
        run("daily", NOW, FakeClient({"bootstrap-static/": bad}), cfg, log=lambda *_: None)
    assert read_manifest(tmp_path) == []
    assert not list(tmp_path.rglob("*.parquet"))


def test_no_entry_id_skips_entry_endpoints(tmp_path):
    cfg = Config(entry_id=None, data_root=tmp_path)
    rec = run("daily", NOW, FakeClient(), cfg, log=lambda *_: None)
    assert "my_entry" not in rec.tables and "players" in rec.tables
