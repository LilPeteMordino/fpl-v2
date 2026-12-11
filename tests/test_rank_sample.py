import pandas as pd

from engine.rank.sample import STORED_COLS, TOP_PAGES, band_pages, draw_pages, eo_table, picks_rows


def test_band_pages_around_rank():
    assert band_pages(3_550_000) == (61_000, 81_000)


def test_band_pages_clamped_at_top():
    assert band_pages(120_000) == (1, 12_400)


def test_band_pages_unknown_rank():
    assert band_pages(None) is None


def test_top_pages():
    assert TOP_PAGES == (1, 200)


def test_draw_pages_deterministic_distinct_in_range():
    a = draw_pages(1, 200, 20, seed=202615)
    assert a == draw_pages(1, 200, 20, seed=202615)
    assert len(set(a)) == 20 and all(1 <= p <= 200 for p in a) and a == sorted(a)


def test_draw_pages_fewer_than_n():
    assert draw_pages(1, 5, 20, 1) == [1, 2, 3, 4, 5]


def _picks(*rows, chip=None):
    return {"picks": [{"element": e, "position": i + 1, "multiplier": m}
                      for i, (e, m) in enumerate(rows)], "active_chip": chip,
            "entry_history": {}}


def test_picks_rows_store_no_identity():
    rows = picks_rows("near", 3, 3_500_000, 700, _picks((1, 2), (2, 1)))
    assert set(rows[0]) == set(STORED_COLS) == {"group", "idx", "rank", "total", "element",
                                               "position", "multiplier", "chip"}
    assert rows[0]["chip"] is None and len(rows) == 2


def test_eo_table_counts_captain_bench_and_tc():
    rows = (picks_rows("near", 0, 1, 1, _picks((10, 2), (11, 1)))
            + picks_rows("near", 1, 2, 1, _picks((10, 0), (12, 3), (11, 1), chip="3xc")))
    t = eo_table(pd.DataFrame(rows)).set_index("element")
    assert t.loc[10, "owned"] == 1.0 and t.loc[10, "captain"] == 0.5 and t.loc[10, "eo"] == 1.0
    assert t.loc[12, "eo"] == 1.5 and t.loc[12, "captain"] == 0.5
    assert t.loc[11, "eo"] == 1.0 and t.loc[11, "captain"] == 0.0
    assert set(t["group"]) == {"near"}


def test_picks_rows_total_is_before_the_sampled_gw():
    """Standings may already include GW n points depending on when the sample runs; the
    stored total is always the total before GW n (net of GW n hits), from entry_history."""
    pk = _picks((1, 2))
    pk["entry_history"] = {"total_points": 800, "points": 50, "event_transfers_cost": 4}
    rows = picks_rows("near", 0, 1, 800, pk)
    assert rows[0]["total"] == 750         # 800 - 50: before GW n's points, after its hit
    assert picks_rows("near", 0, 1, 777, _picks((1, 2)))[0]["total"] == 777   # fallback
