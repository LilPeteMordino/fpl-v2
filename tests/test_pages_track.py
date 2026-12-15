"""Step 6 Track Record builder: same weeks for every line, replay marked, advice scored."""
import json

import pandas as pd
import pytest

from engine.pages.track import advice_points, build_track

XI = list(range(1, 12))


def log_gw(gw, scored=True, chip=None, hits=0, created="2026-12-12T12:00:00", per=None):
    """XI scores 50 in total (captain, player 1, scores 8)."""
    pts = per or {1: 8, **{e: 4 for e in range(2, 12)}, 2: 6}
    s = "2026-12-14T10:00:00" if scored else None
    rows = [(created, gw, "player", e, p if scored else None, "{}", s) for e, p in pts.items()]
    rows.append((created, gw, "captain", 1, 8.0 if scored else None, None, s))
    rows.append((created, gw, "squad", None, None, json.dumps({"xi": XI, "chip": chip}), s))
    if hits:
        for e in (2, 3):                       # every transfer row repeats the total hits
            rows.append((created, gw, "transfer", e, None, json.dumps({"hits": hits}), s))
    return rows


def frame(rows):
    return pd.DataFrame(rows, columns=["created_at", "gw", "record_type", "element_id",
                                       "actual_points", "payload_json", "scored_at"])


def test_advice_points_captain_and_hits():
    assert advice_points(frame(log_gw(15)))[15] == 50 + 8
    assert advice_points(frame(log_gw(15, hits=1)))[15] == 50 + 8 - 4
    assert advice_points(frame(log_gw(15, chip="3xc")))[15] == 50 + 16


def test_advice_points_unscored_gw_skipped():
    assert advice_points(frame([])) == {}
    both = frame(log_gw(15) + log_gw(16, scored=False))
    assert list(advice_points(both)) == [15]


def test_advice_points_uses_last_run_before_deadline():
    early = log_gw(15, created="2026-12-12T10:00:00", per={1: 8, **{e: 0 for e in range(2, 12)}})
    assert advice_points(frame(early + log_gw(15)))[15] == 58


def test_advice_points_missing_player_counts_zero():
    rows = [r for r in log_gw(15) if not (r[2] == "player" and r[3] == 5)]
    assert advice_points(frame(rows))[15] == 58 - 4


def replays(n=16):
    rows = []
    for s, base in (("live_chips", 55), ("B1_do_nothing", 45), ("B2_ppg_x_starts", 47),
                    ("B3_last3_chaser", 50)):
        for g in range(1, n + 1):
            chip = "bboost" if s == "live_chips" and g == 5 else None
            rows.append({"strategy": s, "gw": g, "points": base + g % 3, "chip": chip,
                         "chip_gain_proj": 12.0 if chip else None, "chip_points": 9 if chip else None,
                         "spearman": 0.7, "p_at_20": 0.3})
    return pd.DataFrame(rows)


def you(n=16):
    return pd.DataFrame([{"gw": g, "points": 50 + g, "overall_rank": 1_000_000 - 1000 * g,
                          "chip": "3xc" if g == 3 else None} for g in range(1, n + 1)])


def build(n=16, advice=None, live_from=15, avg_until=None):
    return build_track(replays(n), you(n), {g: 48.0 for g in range(1, (avg_until or n) + 1)},
                       advice if advice is not None else {15: 60, 16: 40}, live_from,
                       {15: {"spearman": 0.65, "p20": 0.25}}, {15: 0.6},
                       {"season": "2026-27", "model_version": "abc+def"})


def line(t, key):
    return next(x for x in t["lines"] if x["key"] == key)


def test_track_lines_cover_same_gws():
    t = build()
    assert t["schema"] == 1 and t["gws"] == list(range(1, 17))
    assert [x["key"] for x in t["lines"]] == ["you", "model", "advice", "B1_do_nothing",
                                              "B2_ppg_x_starts", "B3_last3_chaser", "avg"]
    assert all(len(x["points"]) == 16 for x in t["lines"])
    a = line(t, "advice")
    assert a["points"][:14] == [None] * 14 and a["total"] == 100
    assert a["you_same_weeks"] == 65 + 66 and t["advice_from"] == 15
    assert line(t, "avg")["total"] == 48 * 16
    assert "abc+def" in line(t, "model")["source"]


def test_track_uses_weeks_everyone_has():
    avg = {g: 48.0 for g in range(1, 17)}
    t = build_track(replays(15), you(16), avg, {}, None, {}, {}, {"model_version": "v"})
    assert t["gws"] == list(range(1, 16))
    assert line(t, "advice")["total"] is None


def test_track_replay_flags():
    assert build()["replay_gws"] == list(range(1, 15))
    assert build(live_from=None, advice={})["replay_gws"] == list(range(1, 17))


def test_track_gap_and_rank():
    t = build()
    assert t["rank"][0] == 999_000 and t["rank"][-1] == 984_000
    r = t["by_gw"][0]
    assert r["gw"] == 1 and r["you"] == 51 and r["model"] == 56 and r["gap"] == -5
    assert r["replay"] is True and t["by_gw"][-1]["replay"] is False


def test_track_accuracy_and_chips():
    t = build()
    acc = {a["gw"]: a for a in t["accuracy"]}
    assert acc[1] == {"gw": 1, "spearman": 0.7, "p20": 0.3, "captain_hit": None, "kind": "replay"}
    assert acc[15]["spearman"] == 0.65 and acc[15]["captain_hit"] == 0.6
    assert acc[15]["kind"] == "live" and 16 not in acc
    chips = t["chips"]
    assert {"who": "Model", "chip": "bboost", "gw": 5, "projected": 12.0, "actual": 9,
            "gw_points": 57} in chips
    assert any(c["who"] == "You" and c["chip"] == "3xc" and c["gw"] == 3 and
               c["gw_points"] == 53 for c in chips)
    assert json.dumps(t)


def test_advice_points_bench_boost_adds_bench():
    rows = log_gw(15, chip="bboost")
    rows = [(r[:5] + (json.dumps({"xi": XI, "bench": [12, 13], "chip": "bboost"}),) + r[6:])
            if r[2] == "squad" else r for r in rows]
    s = "2026-12-14T10:00:00"
    rows += [("2026-12-12T12:00:00", 15, "player", e, p, "{}", s) for e, p in ((12, 3), (13, 5))]
    assert advice_points(frame(rows))[15] == 58 + 8


def test_track_stops_at_last_week_every_line_has():
    """Results in but FPL's average not final yet: that week waits, so totals stay comparable."""
    t = build(avg_until=14)
    assert t["gws"][-1] == 14
    assert all(len(x["points"]) == 14 for x in t["lines"])


def test_track_needs_a_final_week():
    """Nothing final yet: no file is better than an empty one."""
    import pytest
    with pytest.raises(ValueError, match="no final gameweek"):
        build_track(replays(1), you(1), {}, {}, None, {}, {}, {"model_version": "v"})


def test_advice_points_counts_hits_already_taken():
    rows = log_gw(15)
    base = advice_points(frame(rows))[15]
    i = next(k for k, r in enumerate(rows) if r[2] == "squad")
    r = rows[i]
    rows[i] = r[:5] + (json.dumps({"xi": XI, "chip": None, "made_hits": 1}),) + r[6:]
    assert advice_points(frame(rows))[15] == base - 4
