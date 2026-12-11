import pandas as pd
import pytest

from engine.rank.eo import estimate_eo, predicted_captains


def picks(rows):
    """rows: (group, idx, element, multiplier); position = order within the manager,
    with multiplier-0 rows placed on the bench (12+)."""
    out, seen = [], {}
    for g, i, e, m in rows:
        k = seen.setdefault((g, i), {"xi": 0, "bench": 11})
        if m == 0:
            k["bench"] += 1
            pos = k["bench"]
        else:
            k["xi"] += 1
            pos = k["xi"]
        out.append((g, i, e, pos, m, None))
    return pd.DataFrame(out, columns=["group", "idx", "element", "position", "multiplier", "chip"])


P = picks([
    ("near", 0, 1, 2), ("near", 0, 2, 1), ("near", 0, 3, 0),
    ("near", 1, 1, 1), ("near", 1, 4, 2), ("near", 1, 3, 0),
])
XP = {1: 5.0, 2: 6.0, 3: 9.0, 4: 6.0}


def test_predicted_captain_is_best_starter_not_bench():
    c = predicted_captains(P, XP).set_index("idx")["element"]
    assert c[0] == 2          # 3 has more xPts but is benched
    assert c[1] == 4


def test_predicted_captain_tie_goes_to_lower_id():
    c = predicted_captains(P, {1: 6.0, 4: 6.0, 2: 1.0}).set_index("idx")["element"]
    assert c[1] == 1


def test_ownership_scaled_by_overall_trend_and_capped():
    t = estimate_eo(P, own_then={1: 0.5, 2: 0.2, 3: 0.4, 4: 0.5},
                    own_now={1: 0.8, 2: 0.3, 3: 0.8, 4: 0.5}, xpts=XP).set_index("element")
    assert t.loc[2, "owned"] == pytest.approx(0.5 * 0.3 / 0.2)   # 0.75
    assert 3 not in t.index or t.loc[3, "owned"] == 0.0           # benched by everyone
    assert t.loc[1, "owned"] == 1.0                               # 1.0 x 1.6 capped


def test_eo_is_owned_plus_captain():
    t = estimate_eo(P, {}, {}, XP)
    assert (t["eo"] == t["owned"] + t["captain"]).all()
    s = t.set_index("element")
    assert s.loc[2, "captain"] == 0.5 and s.loc[4, "captain"] == 0.5 and s.loc[1, "captain"] == 0


def test_unseen_player_gets_scaled_overall_ownership():
    t = estimate_eo(P, own_then={1: 0.5, 2: 0.25, 3: 0.5, 4: 0.25},
                    own_now={1: 0.5, 2: 0.25, 3: 0.5, 4: 0.25, 9: 0.1}, xpts=XP)
    s = t.set_index("element")
    # started 1+.5+.5 = 2.0 against overall .5+.25+.25 = 1.0 (benched 3 not counted) -> ratio 2
    assert s.loc[9, "owned"] == pytest.approx(0.2) and s.loc[9, "captain"] == 0


def test_bench_boost_bench_is_not_a_starter_or_captain():
    p = P.copy()
    p.loc[p["element"] == 3, "multiplier"] = 1          # bench boost: bench multiplier 1
    p["chip"] = "bboost"
    c = predicted_captains(p, XP).set_index("idx")["element"]
    assert c[0] == 2 and c[1] == 4                      # 3 (9 xPts) is on the bench
    t = estimate_eo(p, {}, {}, XP).set_index("element")
    assert 3 not in t.index or t.loc[3, "owned"] == 0.0


def test_free_hit_managers_dropped():
    from engine.rank.eo import usable_picks
    p = P.copy()
    p.loc[p["idx"] == 1, "chip"] = "freehit"
    u = usable_picks(p)
    assert set(u["idx"]) == {0}
