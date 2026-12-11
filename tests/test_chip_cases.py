"""Chip case studies: one row per chip played, projected vs actual."""
import numpy as np
import pandas as pd

from backtest.chip_cases import cases, live_variant


def test_cases_one_row_per_chip_with_projection_and_actual():
    gw = pd.DataFrame({"season": ["2025-26"] * 4, "strategy": ["live"] * 4, "gw": [5, 6, 7, 8],
                       "points": [60, 90, 55, 70], "chip": [None, "bboost", None, "3xc"],
                       "chip_gain_proj": [np.nan, 11.04, np.nan, 7.5],
                       "chip_points": [0, 14, 0, 2]})
    c = cases(gw)
    assert list(c["chip"]) == ["Bench Boost", "Triple Captain"]
    assert list(c["gw"]) == [6, 8]
    assert list(c["projected"]) == [11.0, 7.5] and list(c["actual"]) == [14, 2]
    assert list(c["actual_minus_projected"]) == [3.0, -5.5]


def test_live_variant_matches_live_settings():
    from backtest.frozen import load_frozen
    cfg, pol, _ = load_frozen()
    s = live_variant(cfg, pol)
    assert s.chips and s.chip_rule == "best_week" and s.chip_sight is None
    assert s.chip_set == ("freehit", "bboost", "3xc")
