"""The post-deadline ownership sample job (fake FPL client, tmp data root)."""
import copy
import json
import re
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from engine.ingest.client import FplHttpError, GameUpdating
from engine.rank.sample import STORED_COLS
from jobs import sample as job

NOW = datetime(2026, 12, 12, 14, 0, tzinfo=timezone.utc)
SEASON = "2026-27"


class FakeClient:
    """Standings pages with synthetic ranks; picks from the golden payload.
    `missing`: fraction of each page (50 entries) that 404s."""

    def __init__(self, golden, missing=0.0, updating_after=None):
        self.st, self.pk = golden("standings"), golden("picks")
        self.missing, self.updating_after, self.calls = missing, updating_after, 0

    def get_json(self, path):
        self.calls += 1
        if self.updating_after is not None and self.calls > self.updating_after:
            raise GameUpdating("updating")
        m = re.match(r"leagues-classic/314/standings/\?page_standings=(\d+)", path)
        if m:
            page = int(m.group(1))
            s = copy.deepcopy(self.st)
            for i, r in enumerate(s["standings"]["results"]):
                r["rank"] = (page - 1) * 50 + i + 1
                r["entry"] = page * 100 + i
            return s
        m = re.match(r"entry/(\d+)/event/(\d+)/picks/", path)
        if m:
            if (int(m.group(1)) % 100) < self.missing * 50:
                raise FplHttpError("404")
            return copy.deepcopy(self.pk)
        raise AssertionError(path)


def events(deadline):
    return [{"id": 14, "deadline_time": "2026-12-05T11:00:00Z"},
            {"id": 15, "deadline_time": deadline.strftime("%Y-%m-%dT%H:%M:%SZ")},
            {"id": 16, "deadline_time": "2026-12-19T11:00:00Z"}]


def test_sample_due_after_20_min(tmp_path):
    d = datetime(2026, 12, 12, 13, 30, tzinfo=timezone.utc)
    # GW14's sample is missing too, but only the latest started event counts:
    assert job.sample_due(d + timedelta(minutes=19), events(d), tmp_path, SEASON) is None
    assert job.sample_due(d + timedelta(minutes=21), events(d), tmp_path, SEASON) == 15
    meta = tmp_path / "ownership" / SEASON / "gw15_meta.json"
    meta.parent.mkdir(parents=True)
    meta.write_text("{}")
    assert job.sample_due(d + timedelta(minutes=21), events(d), tmp_path, SEASON) is None


def _run(tmp_path, golden, rank=3_550_000, **kw):
    return job.run_sample(tmp_path, NOW, FakeClient(golden, **kw), 15, SEASON, rank,
                          log=lambda *_: None)


def test_run_sample_writes_three_files_without_names(tmp_path, golden):
    path = _run(tmp_path, golden)
    d = tmp_path / "ownership" / SEASON
    picks = pd.read_parquet(d / "gw15.parquet")
    assert tuple(picks.columns) == STORED_COLS
    eo = pd.read_parquet(d / "gw15_eo.parquet")
    assert set(eo.columns) == {"group", "element", "owned", "captain", "eo"}
    meta = json.loads((d / "gw15_meta.json").read_text())
    assert meta["groups"]["near"]["n"] == 1000 and meta["groups"]["top"]["n"] == 1000
    g = meta["groups"]["near"]
    assert (g["lo_rank"], g["hi_rank"]) == (3_049_951, 4_050_000)
    near = picks[picks["group"] == "near"]
    assert near["rank"].between(3_049_951, 4_050_000).all()
    assert meta["seed"] == 202615 and path == d / "gw15_meta.json"
    assert meta["groups"]["near"]["band_managers"] == 1_000_050


def test_rank_unknown_skips_near_group(tmp_path, golden):
    _run(tmp_path, golden, rank=None)
    meta = json.loads((tmp_path / "ownership" / SEASON / "gw15_meta.json").read_text())
    assert meta["groups"]["near"]["skipped"] == "rank unknown"
    assert meta["groups"]["top"]["n"] == 1000


def test_missing_managers_skipped_and_counted(tmp_path, golden):
    _run(tmp_path, golden, missing=0.04)
    meta = json.loads((tmp_path / "ownership" / SEASON / "gw15_meta.json").read_text())
    assert meta["groups"]["near"]["skipped"] == 40 and meta["groups"]["near"]["n"] == 960


def test_too_many_missing_writes_nothing(tmp_path, golden):
    assert _run(tmp_path, golden, missing=0.25) is None
    assert not (tmp_path / "ownership").exists() or not any((tmp_path / "ownership").rglob("*"))


def test_game_updating_leaves_no_files(tmp_path, golden):
    with pytest.raises(GameUpdating):
        _run(tmp_path, golden, updating_after=100)
    assert not any(p.is_file() for p in (tmp_path).rglob("*"))


def test_main_returns_0_when_updating(monkeypatch, tmp_path):
    def boom(*a, **k):
        raise GameUpdating("updating")
    monkeypatch.setattr(job.ep, "bootstrap", boom)
    monkeypatch.setattr(job, "load_config", lambda: type("C", (), {"data_root": str(tmp_path),
                                                                    "min_interval_s": 0})())
    monkeypatch.setattr(job, "FplClient", lambda cfg: None)
    assert job.main() == 0


def test_captain_hit_rate():
    rows = []
    for idx, cap in enumerate([1, 1, 2]):
        for e in (1, 2, 3):
            rows.append({"group": "near", "idx": idx, "element": e,
                         "multiplier": 2 if e == cap else (0 if e == 3 else 1)})
    xp = {1: 6.0, 2: 4.0, 3: 9.0}           # 3 is benched by everyone
    assert job.captain_hit_rate(pd.DataFrame(rows), xp) == pytest.approx(2 / 3)
    assert job.captain_hit_rate(pd.DataFrame(rows), {}) is None
