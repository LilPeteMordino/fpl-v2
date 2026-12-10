"""Leak guard: nothing about GW N or later may change the GW-N projections."""
import numpy as np
import pandas as pd
import pytest

from backtest.strategies import Strategy, projections
from backtest.tune import HoldoutError, guard, projection_score
from engine.history import SeasonData, load_season
from engine.history.canonical import STAT_COLS
from engine.model.config import ModelConfig
from engine.model.project import project
from engine.view import HistoryView


def scramble_future(data: SeasonData, n: int, seed=0) -> SeasonData:
    """Randomise every result at gw >= n and every price after n. Keeps who is in the
    game at n (id, team, position, price at the GW-n deadline) and the fixture list."""
    rng = np.random.default_rng(seed)
    g = data.gws.copy()
    fut = g["gw"] >= n
    for c in STAT_COLS + ["selected", "transfers_balance"]:
        vals = g.loc[fut, c].to_numpy(dtype=float, na_value=np.nan)
        g.loc[fut, c] = rng.permutation(np.nan_to_num(vals) * 3 + 1)
    later = g["gw"] > n
    g.loc[later, "value"] = rng.integers(40, 150, later.sum())
    fx = data.fixtures.copy()
    f = fx["gw"] >= n
    fx.loc[f, ["team_h_score", "team_a_score"]] = rng.integers(0, 9, (f.sum(), 2))
    return SeasonData(data.season, g, fx, data.players, data.rules)


@pytest.fixture(scope="module")
def seasons():
    return load_season("2025-26"), load_season("2024-25")


@pytest.mark.parametrize("n", [1, 2, 7, 20, 38])
def test_model_projections_ignore_the_future(seasons, n):
    data, prior = seasons
    gws = [g for g in range(n, n + 5) if g <= 38]
    a = project(HistoryView.build(data, n, prior), gws)
    b = project(HistoryView.build(scramble_future(data, n), n, prior), gws)
    pd.testing.assert_frame_equal(a, b)


@pytest.mark.parametrize("projector", ["ppg", "last3"])
def test_baseline_projections_ignore_the_future(seasons, projector):
    data, prior = seasons
    s = Strategy("x", projector)
    for n in (4, 21):
        a = projections(s, HistoryView.build(data, n, prior), [n, n + 1])
        b = projections(s, HistoryView.build(scramble_future(data, n), n, prior), [n, n + 1])
        pd.testing.assert_frame_equal(a, b)


def test_view_exposes_no_results_for_current_gw(seasons):
    data, prior = seasons
    v = HistoryView.build(data, 10, prior)
    assert v.past["gw"].max() == 9
    assert set(v.roster().columns) == {"element", "code", "position", "team", "value"}
    assert "team_h_score" not in v.schedule([10]).columns


def test_scramble_actually_changes_the_future(seasons):
    data, _ = seasons
    s = scramble_future(data, 10)
    assert not s.gws[s.gws.gw >= 10]["total_points"].equals(data.gws[data.gws.gw >= 10]["total_points"])


def test_tuning_refuses_holdout():
    with pytest.raises(HoldoutError):
        guard(["2025-26", "2026-27"])
    with pytest.raises(HoldoutError):
        projection_score(ModelConfig(), ["2026-27"])
