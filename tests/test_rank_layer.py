"""Differentials and the rank context assembled for the Decision Screen."""
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from engine.rank.differentials import find_differentials
from engine.rank.points import PointsTable

DATA = Path(__file__).resolve().parent.parent / "data"
NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)

TABLE = PointsTable(pd.DataFrame({
    "position": ["MID", "MID", "MID", "FWD", "FWD"], "band": [8, 8, 8, 8, 8],
    "points": [2, 10, 3, 2, 12], "n": [17, 2, 1, 9, 1]}))


def proj(rows):
    """rows: (element, xpts per GW for 5 GWs, xmins)"""
    out = []
    for e, x, m in rows:
        for g in range(15, 20):
            out.append({"element": e, "gw": g, "xpts": x, "xmins": m, "web_name": f"p{e}"})
    return pd.DataFrame(out)


def players(rows):
    """rows: (id, element_type, team, now_cost)"""
    return pd.DataFrame(rows, columns=["id", "element_type", "team", "now_cost"]).assign(
        web_name=lambda d: "p" + d["id"].astype(str))


SQUAD = [1, 2, 3]                 # 1, 2 MID (team 1, 2), 3 FWD (team 1)
PL = players([(1, 3, 1, 60), (2, 3, 2, 50), (3, 4, 1, 70),
              (10, 3, 3, 55), (11, 3, 3, 80), (12, 3, 1, 50), (13, 4, 4, 70), (14, 3, 5, 50)])
PR = proj([(1, 3.0, 85), (2, 4.0, 85), (3, 4.0, 85),
           (10, 5.0, 85), (11, 6.0, 85), (12, 5.5, 85), (13, 4.5, 85), (14, 6.5, 60)])
EO = {10: 0.05, 11: 0.04, 12: 0.02, 13: 0.09, 14: 0.01, 1: 0.5, 2: 0.3, 3: 0.4}


def test_differentials_budget_club_eo_xmins():
    d = find_differentials(PR, PL, SQUAD, bank=5, eo_near=EO, table=TABLE, gw=15)
    ids = [x["id"] for x in d]
    assert 11 not in ids          # 80 > bank 5 + sell 60 (lowest-xPts MID is 1)
    assert 14 not in ids          # xMins 60 < 75
    assert 12 in ids              # team 1: selling 1 (team 1) keeps it at 2 of 3
    assert ids[0] == 12 and ids == sorted(ids, key=lambda e: -PR[PR.element == e].xpts.sum())
    x = next(x for x in d if x["id"] == 12)
    assert x["replaces"] == "p1" and x["eo_near"] == 2.0 and x["xpts5"] == 27.5


def test_differentials_club_limit():
    sq = [1, 2, 3, 20]
    pl = pd.concat([PL, players([(20, 2, 1, 45)])])
    pr = pd.concat([PR, proj([(20, 1.0, 85)])])
    d = find_differentials(pr, pl, sq, bank=5, eo_near={**EO, 20: 0.5}, table=TABLE, gw=15)
    # three from team 1 already (1, 3, 20); selling MID 1 frees one slot -> 12 still allowed
    assert 12 in [x["id"] for x in d]
    sq2 = [2, 3, 20, 21]
    pl2 = pd.concat([pl, players([(21, 2, 1, 45)])])
    d2 = find_differentials(pd.concat([pr, proj([(21, 1.0, 85)])]), pl2, sq2, 5,
                            {**EO, 20: .5, 21: .5}, TABLE, 15)
    assert 12 not in [x["id"] for x in d2]   # selling MID 2 (team 2) leaves team 1 at 3


def test_differentials_eo_threshold_and_empty():
    d = find_differentials(PR, PL, SQUAD, 5, {**EO, 12: 0.10, 10: 0.5, 13: 0.5}, TABLE, 15)
    assert d == []


def test_differentials_variance_bands():
    d = find_differentials(PR, PL, SQUAD, 50, EO, TABLE, 15)
    v = {x["id"]: (x["haul_pct"], x["variance"]) for x in d}
    assert v[12] == (10.0, "Medium")
    assert v[13] == (10.0, "Medium")


def test_differentials_max_five():
    many = [(100 + i, 3, 6 + i % 10, 40) for i in range(8)]
    pl = pd.concat([PL, players(many)])
    pr = pd.concat([PR, proj([(100 + i, 5.0, 85) for i in range(8)])])
    d = find_differentials(pr, pl, SQUAD, 5, {**EO, **{100 + i: 0.0 for i in range(8)}},
                           TABLE, 15)
    assert len(d) == 5


# --- rank_context on a copy of the real data -----------------------------------------

@pytest.fixture(scope="module")
def base(tmp_path_factory):
    if not (DATA / "manifest.jsonl").exists():
        pytest.skip("no snapshot data")
    root = tmp_path_factory.mktemp("data")
    for p in ("tables", "manifest.jsonl"):
        src = DATA / p
        (shutil.copytree if src.is_dir() else shutil.copy)(src, root / p)
    from backtest.frozen import load_frozen
    from engine.live import recommend
    cfg, pol, _ = load_frozen()
    return root, recommend(root, NOW, cfg, pol)


def write_sample(root, gw, rec, near=True):
    d = root / "ownership" / "2026-27"
    d.mkdir(parents=True, exist_ok=True)
    rows = []
    groups = {}
    for group in (["near"] if near else []) + ["top"]:
        for idx in range(3):
            for pos, e in enumerate(list(rec.xi) + list(rec.bench)):
                mult = 2 if e == rec.captain else (1 if pos < 11 else 0)
                rows.append({"group": group, "idx": idx, "rank": 3_500_000 + idx,
                             "total": 760 + idx * 3, "element": int(e), "position": pos + 1,
                             "multiplier": mult, "chip": None})
        groups[group] = {"n": 3, "skipped": 0, "lo_rank": 1, "hi_rank": 3000,
                         "band_managers": 3000, "pages": 1}
    if not near:
        groups["near"] = {"n": 0, "skipped": "rank unknown"}
    from engine.rank.sample import eo_table
    p = pd.DataFrame(rows)
    p.to_parquet(d / f"gw{gw}.parquet", index=False)
    eo_table(p).to_parquet(d / f"gw{gw}_eo.parquet", index=False)
    (d / f"gw{gw}_meta.json").write_text(json.dumps(
        {"gw": gw, "season": "2026-27", "taken_at": "2026-12-05T12:00:00+00:00",
         "my_rank": 3552324, "seed": 1, "groups": groups, "captain_hit_rate": 0.7}))


def fresh(base, tmp_path):
    root, rec = base
    r = tmp_path / "d"
    shutil.copytree(root, r)
    return r, rec


def test_rank_context_none_without_sample(base, tmp_path):
    from engine.rank.layer import rank_context
    root, rec = fresh(base, tmp_path)
    assert rank_context(root, rec, NOW) is None


def test_rank_context_none_when_sample_stale(base, tmp_path):
    from engine.rank.layer import rank_context
    root, rec = fresh(base, tmp_path)
    write_sample(root, rec.gw - 3, rec)
    assert rank_context(root, rec, NOW) is None


def test_rank_context_near_skipped_keeps_eo(base, tmp_path):
    from engine.rank.layer import rank_context
    root, rec = fresh(base, tmp_path)
    write_sample(root, rec.gw - 1, rec, near=False)
    r = rank_context(root, rec, NOW)
    assert r["captain"] is None and r["differentials"] == []
    assert r["eo"][rec.captain]["top"] > 0 and r["eo"][rec.captain]["near"] is None


def test_rank_context_shape(base, tmp_path):
    from engine.rank.layer import rank_context
    root, rec = fresh(base, tmp_path)
    write_sample(root, rec.gw - 1, rec)
    r = rank_context(root, rec, NOW)
    assert set(r) == {"sample", "eo", "captain", "differentials"}
    assert r["sample"] == {"gw": rec.gw - 1, "n_near": 3, "n_top": 3,
                           "taken_at": "2026-12-05T12:00:00+00:00", "captain_hit_rate": 0.7}
    c = r["captain"]
    assert c["protect"]["id"] in rec.xi and c["recommended"] in ("protect", "chase")
    keys = {"id", "xpts", "eo_near", "eo_top", "captain_eo_near", "captain_eo_top",
            "rank_mean", "rank_p10", "rank_p90"}
    assert set(c["protect"]) == keys
    assert c["chase"] is None or set(c["chase"]) == keys
    e = r["eo"][rec.captain]
    assert 0 <= e["near"] <= 300 and e["near"] == round(e["near"], 1)


def test_my_total_matches_field_timing():
    from engine.rank.layer import my_total_at
    hist = pd.DataFrame({"event": [13, 14, 15], "total_points": [705, 764, 790]})
    # GW15 live points known for the field -> compare totals after GW15
    assert my_total_at(hist, 15, have_live=True) == 790
    # GW15 still being played (no post_gw live table yet): both sides at GW14
    assert my_total_at(hist, 15, have_live=False) == 764
    assert my_total_at(hist.iloc[:0], 1, have_live=False) == 0
