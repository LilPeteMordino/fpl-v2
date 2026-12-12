"""Saving overrides.toml reworks the pages on the next tick, without new FPL data."""
import json
import shutil
from datetime import datetime, timezone
from types import SimpleNamespace

import pandas as pd
import pytest

import jobs.tick as tick
from engine.overrides import overrides_hash, overrides_path
from engine.pages.track import advice_points
from tests.pinned import DATA

SAKA = '[[player]]\nname = "Saka"\ngw = 15\nplays = 100\nnote = "Starts"\n'


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "data"
    shutil.copytree(DATA, r)
    return r


def written(root, decision="none", board="none", chips="none"):
    for folder, h in (("decisions", decision), ("board", board), ("chips", chips)):
        (root / folder).mkdir(exist_ok=True)
        (root / folder / "latest.json").write_text(
            json.dumps({"meta": {} if h is None else {"overrides": h}}), encoding="utf-8")


def test_overrides_changed(root):
    assert tick.overrides_changed(root)                    # nothing written yet
    written(root)
    assert not tick.overrides_changed(root)
    written(root, decision=None)                           # written before Step 7
    assert tick.overrides_changed(root)
    written(root)
    overrides_path(root).write_text(SAKA, encoding="utf-8")
    assert tick.overrides_changed(root)
    h = overrides_hash(root)
    written(root, decision=h)                              # the ownership job rewrites only this
    assert tick.overrides_changed(root)
    written(root, h, h)
    assert tick.stale_pages(root) == ["chips"]
    written(root, h, h, h)
    assert not tick.overrides_changed(root)


@pytest.fixture
def ticked(root, monkeypatch):
    """Run main() with a fake FPL and a given 'due'; returns the after_snapshot kinds."""
    def go(due=None, argv=()):
        calls = []
        monkeypatch.setattr(tick, "load_config", lambda: SimpleNamespace(data_root=str(root)))
        monkeypatch.setattr(tick, "FplClient", lambda cfg: None)
        monkeypatch.setattr(tick.ep, "bootstrap", lambda c: {"events": []})
        monkeypatch.setattr(tick.ep, "fixtures", lambda c: [])
        monkeypatch.setattr(tick, "decide", lambda *a: due or {})
        monkeypatch.setattr(tick, "run", lambda *a, **k: None)
        monkeypatch.setattr(tick, "after_snapshot", lambda kind, r, now: calls.append(kind))
        assert tick.main(list(argv)) == 0
        return calls
    return go


def test_rework_only_when_changed_and_nothing_due(root, ticked, capsys):
    written(root)
    assert ticked() == []
    overrides_path(root).write_text(SAKA, encoding="utf-8")
    assert ticked() == ["overrides"]
    assert ticked(due={"daily": 15}) == ["daily"]
    capsys.readouterr()
    assert ticked(argv=["--dry-run"]) == []
    assert "overrides file changed" in capsys.readouterr().out


def test_a_failing_board_is_retried_alone(root, ticked, monkeypatch):
    """Otherwise every tick would rewrite, and commit, the decision too."""
    import jobs.board
    calls = []

    def boom(*a, **k):
        calls.append("board")
        raise RuntimeError("broken")
    monkeypatch.setattr(jobs.board, "write_board", boom)
    written(root, board="old")
    assert ticked() == [] and calls == ["board"]


def test_rework_kind_follows_the_deadline(root):
    """After a pre-deadline run the log must hold the advice on screen, until the deadline."""
    before = datetime(2026, 12, 12, 12, 40, tzinfo=timezone.utc)
    after = datetime(2026, 12, 12, 14, 0, tzinfo=timezone.utc)
    assert tick.rework_kind(root, before) == "overrides"   # newest snapshot is a daily one
    last = json.loads((root / "manifest.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    with open(root / "manifest.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({**last, "ts": "20261212T1210Z", "kind": "pre_deadline"}) + "\n")
    assert tick.rework_kind(root, before) == "pre_deadline"
    assert tick.rework_kind(root, after) == "overrides"


@pytest.mark.slow
def test_rework_rewrites_every_page(root):
    now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    overrides_path(root).write_text(SAKA, encoding="utf-8")
    tick.after_snapshot("overrides", root, now)
    d, b = (json.loads((root / f / "latest.json").read_text(encoding="utf-8"))
            for f in ("decisions", "board"))
    assert (root / "chips" / "latest.json").exists()
    assert any(a["text"].startswith("Your override: Saka 100%") for a in d["alerts"])
    saka = next(r for r in b["players"] if r["id"] == 12)
    assert saka["xmins"] > 60 and saka["avail_note"].startswith("GW15: your override: 100%")
    assert not (root / "app.sqlite").exists()              # not logged: no deadline run yet
    assert not tick.overrides_changed(root)


def test_scoring_uses_last_run():
    def run(created, element):
        return [{"created_at": created, "gw": 15, "record_type": "squad", "element_id": None,
                 "actual_points": None, "scored_at": "x",
                 "payload_json": json.dumps({"xi": [element], "bench": []})},
                {"created_at": created, "gw": 15, "record_type": "player", "element_id": 1,
                 "actual_points": 2.0, "scored_at": "x", "payload_json": None},
                {"created_at": created, "gw": 15, "record_type": "player", "element_id": 2,
                 "actual_points": 9.0, "scored_at": "x", "payload_json": None}]
    log = pd.DataFrame(run("2026-12-12T11:30:00+00:00", 1) + run("2026-12-12T12:50:00+00:00", 2))
    assert advice_points(log) == {15: 9.0}
