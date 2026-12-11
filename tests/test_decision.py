"""Decision payload: the JSON the Decision Screen draws (Step 3)."""
import dataclasses
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import pytest

from engine.chips.planner import ChipFlag
from engine.decision import build_alerts, build_decision, chip_tile, fixture_text, player_why
from engine.model.project import PARTS

DATA = Path(__file__).resolve().parent.parent / "data"
NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)


def parts(**kw):
    row = {k: 0.0 for k in PARTS}
    row.update(kw)
    return row


def test_fixture_text_home_away_blank_double():
    fx = pd.DataFrame({"event": [15, 15, 16, 16], "team_h": [1, 3, 1, 4], "team_a": [2, 1, 5, 1],
                       "kickoff_time": ["2026-12-12T15:00:00Z", "2026-12-13T15:00:00Z",
                                        "2026-12-19T15:00:00Z", "2026-12-20T15:00:00Z"]})
    short = {1: "MCI", 2: "CHE", 3: "ARS", 4: "TOT", 5: "NFO"}
    assert fixture_text(2, 15, fx, short) == "mci (A)"
    assert fixture_text(3, 15, fx, short) == "MCI (H)"
    assert fixture_text(5, 15, fx, short) == "BLANK"
    assert fixture_text(1, 15, fx, short) == "CHE (H) + ars (A)"


def test_player_why_top_three_parts():
    row = {"xmins": 88, "n_fix": 1, "avail": 1.0,
           **parts(pts_att=2.6, pts_app=1.9, pts_bonus=0.4, pts_cs=0.1)}
    assert player_why(row) == "xMins 88 · goals and assists 2.6 · appearance 1.9 · bonus 0.4"
    assert "blank GW" in player_why({"xmins": 0, "n_fix": 0, "avail": 1.0, **parts()})
    assert "50% chance of playing" in player_why(
        {"xmins": 40, "n_fix": 1, "avail": 0.5, **parts(pts_app=1.0)})


def _players(**over):
    base = {"id": [1, 2, 3], "web_name": ["Alpha", "Bravo", "Charlie"], "status": ["a"] * 3,
            "chance_of_playing_next_round": [None] * 3, "news": [""] * 3,
            "price_change_projections": ['[{"offset":0,"likelihood":0}]'] * 3}
    df = pd.DataFrame(base)
    for col, vals in over.items():
        df[col] = vals
    return df


def _proj(xmins=(90, 90, 90)):
    return pd.DataFrame({"element": [1, 2, 3], "xmins": list(xmins)})


def test_alerts_clean_squad():
    assert build_alerts([1, 2, 3], [1, 2, 3], _players(), _proj()) == [
        {"level": "ok", "text": "No injuries or doubts in your squad."}]


def test_alerts_thresholds():
    pl = _players(status=["d", "a", "a"], chance_of_playing_next_round=[75, None, None],
                  news=["Knock - 75% chance of playing", "", ""],
                  price_change_projections=['[{"offset":0,"likelihood":-3}]',
                                            '[{"offset":0,"likelihood":-2}]',
                                            '[{"offset":0,"likelihood":2}]'])
    alerts = build_alerts([1, 2, 3], [1, 2, 3], pl, _proj(xmins=(90, 55, 90)))
    texts = " | ".join(a["text"] for a in alerts)
    warns = [a["text"] for a in alerts if a["level"] == "warn"]
    assert any("Alpha" in t and "Knock" in t for t in warns)
    assert any("Bravo" in t and "rotation" in t for t in warns)
    assert "Alpha very likely to fall" in texts
    assert "Bravo likely to fall" in texts
    assert any(a["level"] == "info" and "Charlie likely to rise" in a["text"] for a in alerts)
    assert not any(a["level"] == "ok" for a in alerts)


CHIPS = pd.DataFrame({"name": ["wildcard", "wildcard", "freehit", "bboost", "3xc", "freehit",
                               "bboost", "3xc"],
                      "start_event": [2, 20, 2, 1, 1, 20, 20, 20],
                      "stop_event": [19, 38, 19, 19, 19, 38, 38, 38]})


def test_chip_tile_states():
    used = pd.DataFrame({"name": ["3xc", "freehit", "wildcard", "bboost"], "event": [3, 9, 13, 14]})
    best = {"freehit": (31, 12.3), "bboost": (26, 9.14), "3xc": (26, 8.0)}
    s = chip_tile(ChipFlag(None, None, best), used, CHIPS, 15)
    assert s["state"] == "none_left" and "GW20" in s["text"]
    assert [b["chip"] for b in s["best"]] == ["freehit", "bboost", "3xc"]
    assert s["best"][1] == {"chip": "bboost", "name": "Bench Boost", "gw": 26, "value": 9.1}
    s2 = chip_tile(ChipFlag(None, None, best), used.iloc[:3], CHIPS, 15)
    assert s2["state"] == "not_advised" and s2["text"] == "None advised this week."
    s3 = chip_tile(None, used.iloc[:3], CHIPS, 15)
    assert s3["state"] == "not_advised" and "Bench Boost" in s3["text"]
    assert "Step 5" not in s3["text"] and s3["best"] == []


def test_chip_tile_play_copy():
    used = pd.DataFrame({"name": ["3xc"], "event": [3]})
    s = chip_tile(ChipFlag("bboost", 8.06, {}), used, CHIPS, 15)
    assert s["state"] == "play"
    assert s["text"] == "Play Bench Boost this week: +8.1 pts projected. Best week left for it."


@pytest.fixture(scope="module")
def real():
    if not (DATA / "manifest.jsonl").exists():
        pytest.skip("no snapshot data")
    from backtest.frozen import load_frozen
    from engine.live import recommend
    from engine.store.snapshots import latest_table, read_manifest
    cfg, pol, _ = load_frozen()
    rec = recommend(DATA, NOW, cfg, pol)
    t = {n: latest_table(DATA, n) for n in ("players", "teams", "fixtures", "my_chips", "chips")}
    snap = read_manifest(DATA)[-1]
    return rec, t, snap


def _build(rec, t, snap):
    return build_decision(rec, t["players"], t["teams"], t["fixtures"], t["my_chips"], t["chips"],
                          season=snap.season, snapshot_ts=snap.ts, snapshot_kind=snap.kind,
                          deadline="2026-12-12T13:30:00Z", model_version="test", now=NOW)


def test_build_decision_real_gw15(real):
    rec, t, snap = real
    p = _build(rec, t, snap)
    assert p["schema"] == 2 and p["meta"]["gw"] == 15
    assert len(p["xi"]) == 11 and len(p["bench"]) == 4
    assert p["bench"][0]["pos"] == "GK"
    caps = [x for x in p["xi"] if x["role"] == "C"]
    assert len(caps) == 1 and caps[0]["id"] == p["captain"]["id"]
    assert p["summary"]["bank_after"] >= 0
    ids = {x["id"] for x in p["xi"] + p["bench"]}
    assert all(tr["in"]["id"] in ids for tr in p["transfers"])
    assert [x["pos"] for x in p["xi"]] == sorted(
        [x["pos"] for x in p["xi"]], key=["GK", "DEF", "MID", "FWD"].index)
    json.dumps(p)


def test_build_decision_no_transfers(real):
    rec, t, snap = real
    rec0 = dataclasses.replace(rec, outs=[], ins=[], gain=0.0, hits=0)
    p = _build(rec0, t, snap)
    cap = next(x["name"] for x in p["xi"] if x["role"] == "C")
    assert p["summary"]["headline"] == f"No transfers. Captain {cap}."
    assert p["summary"]["ft_after"] == min(rec.free_transfers + 1, 5)
    assert p["transfers"] == []


def test_build_decision_captain_blank(real):
    rec, t, snap = real
    fx = t["fixtures"]
    cap_team = int(t["players"].set_index("id").loc[rec.captain, "team"])
    gw15 = (fx["event"] == 15) & ((fx.team_h == cap_team) | (fx.team_a == cap_team))
    p = _build(rec, {**t, "fixtures": fx[~gw15]}, snap)
    assert p["captain"]["fixture"] == "BLANK"
    assert next(x for x in p["xi"] if x["role"] == "C")["fixture"] == "BLANK"


def test_transfers_sorted_and_points_gain(real):
    rec, t, snap = real
    p = _build(rec, t, snap)
    gains = [tr["gain"] for tr in p["transfers"]]
    assert gains == sorted(gains, reverse=True)
    assert p["summary"]["gain_points"] == round(sum(gains) - 4 * p["summary"]["hits"], 1)


def _rank(rec, recommended="protect", chase=True):
    proj = rec.projections[rec.projections["gw"] == rec.gw].drop_duplicates("element")
    x = proj.set_index("element")["xpts"]
    xi = sorted(rec.xi, key=lambda e: -x[e])
    blk = lambda e, m: {"id": int(e), "xpts": float(x[e]), "eo_near": 50.0, "eo_top": 80.0,
                        "captain_eo_near": 30.0, "captain_eo_top": 60.0, "rank_mean": m,
                        "rank_p10": m - 100000.0, "rank_p90": m + 100000.0}
    eo = {int(e): {"near": 12.5, "top": 40.0} for e in rec.squad}
    diff = [{"id": 999, "name": "<b>Diff</b>", "pos": "MID", "team": 1, "price": 55,
             "eo_near": 3.1, "xpts5": 25.0, "xpts": 5.0, "xmins": 85.0, "haul_pct": 12.0,
             "variance": "Medium", "replaces": "Someone", "replaces_id": 1, "why": "w"}]
    return {"sample": {"gw": rec.gw - 1, "n_near": 1000, "n_top": 1000,
                       "taken_at": "2026-12-05T12:00:00+00:00", "captain_hit_rate": 0.7},
            "eo": eo,
            "captain": {"protect": blk(xi[0], 20000.0),
                        "chase": blk(xi[3], 30000.0 if recommended == "chase" else -10000.0)
                        if chase else None, "recommended": recommended},
            "differentials": diff}


def _build_r(rec, t, snap, rank):
    return build_decision(rec, t["players"], t["teams"], t["fixtures"], t["my_chips"], t["chips"],
                          season=snap.season, snapshot_ts=snap.ts, snapshot_kind=snap.kind,
                          deadline="2026-12-12T13:30:00Z", model_version="test", now=NOW,
                          rank=rank)


def test_build_decision_without_rank_has_null_blocks(real):
    rec, t, snap = real
    p = _build(rec, t, snap)
    assert p["ownership"] is None and p["differentials"] == []
    assert "protect" not in p["captain"]
    assert all(x["eo_near"] is None and x["eo_top"] is None for x in p["xi"] + p["bench"])


def test_build_decision_with_rank_protect(real):
    rec, t, snap = real
    r = _rank(rec)
    p = _build_r(rec, t, snap, r)
    assert p["ownership"] == r["sample"]
    c = p["captain"]
    assert c["recommended"] == "protect" and c["id"] == c["protect"]["id"]
    assert c["protect"]["name"] and c["protect"]["fixture"] and c["chase"]["name"]
    assert all(x["eo_near"] == 12.5 and x["eo_top"] == 40.0 for x in p["xi"])
    d = p["differentials"][0]
    assert d["team"] == t["teams"].set_index("id").at[1, "short_name"] and d["fixture"]


def test_build_decision_chase_recommended_moves_captain(real):
    rec, t, snap = real
    r = _rank(rec, "chase")
    p = _build_r(rec, t, snap, r)
    chase = r["captain"]["chase"]["id"]
    assert p["captain"]["id"] == chase
    assert next(x for x in p["xi"] if x["role"] == "C")["id"] == chase
    assert p["summary"]["headline"].endswith(f"Captain {p['captain']['name']}.")
    proj = rec.projections[rec.projections["gw"] == rec.gw].drop_duplicates("element")
    x = proj.set_index("element")["xpts"]
    best_other = max((e for e in rec.xi if e != chase), key=lambda e: x[e])
    assert p["vice"]["id"] == best_other


def test_build_decision_no_chase(real):
    rec, t, snap = real
    p = _build_r(rec, t, snap, _rank(rec, chase=False))
    assert p["captain"]["chase"] is None
    json.dumps(p)


def test_chip_tile_half_used_edge():
    """'All used' is only said when chips were open this week and every one was played."""
    late = CHIPS[CHIPS["start_event"] >= 20]
    none = pd.DataFrame({"name": [], "event": []})
    s = chip_tile(ChipFlag(None, None, {}), none, late, 15)          # nothing open yet
    assert s["state"] == "none_left"
    assert s["text"] == "None this week. No chips are open; the next set opens in GW20."
    s = chip_tile(ChipFlag(None, None, {}), none, CHIPS.iloc[0:0], 15)   # no chip data at all
    assert "used" not in s["text"]
    used = pd.DataFrame({"name": ["3xc", "freehit", "wildcard", "bboost"], "event": [3, 9, 13, 14]})
    s = chip_tile(ChipFlag(None, None, {}), used, CHIPS, 15)
    assert s["text"] == ("None this week. All chips for this half are used; the next set opens "
                         "in GW20.")
