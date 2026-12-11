from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from engine.rank.points import BAND, PointsTable, load_points_table

DF = pd.DataFrame({
    "position": ["MID"] * 6 + ["DEF"] * 2,
    "band":     [0, 0, 8, 8, 8, 8, 4, 4],
    "points":   [0, 1, 0, 12, 2, 10, 2, 6],
    "n":        [5, 5, 1, 1, 1, 1, 3, 1],
})


def test_band_size():
    assert BAND == 0.5


def test_draw_shape_and_band_contents():
    t = PointsTable(DF)
    d = t.draw(["MID", "MID", "DEF"], [4.1, 0.2, 2.2], 2000, np.random.default_rng(1))
    assert d.shape == (3, 2000)
    assert set(np.unique(d[0])) <= {0, 12, 2, 10}
    assert set(np.unique(d[1])) <= {0, 1}
    assert set(np.unique(d[2])) <= {2, 6}
    assert abs((d[2] == 2).mean() - 0.75) < 0.05        # weights n are respected


def test_out_of_range_xpts_clamps():
    t = PointsTable(DF)
    d = t.draw(["MID", "MID"], [15.0, -1.0], 500, np.random.default_rng(2))
    assert set(np.unique(d[0])) <= {0, 12, 2, 10}
    assert set(np.unique(d[1])) <= {0, 1}


def test_haul_prob():
    t = PointsTable(DF)
    assert t.haul_prob("MID", 4.2) == pytest.approx(0.5)
    assert t.haul_prob("DEF", 2.0) == 0.0


def test_same_seed_same_draws():
    t = PointsTable(DF)
    a = t.draw(["MID"], [4.0], 100, np.random.default_rng(7))
    b = t.draw(["MID"], [4.0], 100, np.random.default_rng(7))
    assert (a == b).all()


def test_committed_table_has_no_holdout():
    t = load_points_table()
    assert set(t.df["seasons"].unique()) == {"2023-24,2024-25,2025-26"}
    assert set(t.df["position"]) == {"GK", "DEF", "MID", "FWD"}
