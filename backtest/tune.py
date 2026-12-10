"""Tune on pre-holdout seasons only, then freeze.

    python -m backtest.tune

1) w_recent chosen by projection accuracy (mean per-GW Spearman).
2) transfer policy (look-ahead, hit margin, FT threshold) chosen by season points.
Refuses to touch the holdout season (2026-27).
"""
from __future__ import annotations

import itertools
import sys
import time

import numpy as np
import pandas as pd

from backtest.frozen import write_frozen
from backtest.runner import load_with_prior, projection_metrics, simulate
from backtest.strategies import Strategy, fixture_counts
from engine.model.config import ModelConfig
from engine.model.project import project
from engine.opt.milp import TransferPolicy
from engine.rules import HOLDOUT_SEASON
from engine.view import HistoryView

TUNE_SEASONS = ["2023-24", "2024-25", "2025-26"]
W_GRID = [0.3, 0.5, 0.7]
HORIZONS = [1, 3, 5]
HIT_MARGINS = [2.0, 5.0]
FT_GAINS = [0.5, 2.0]


class HoldoutError(RuntimeError):
    pass


def guard(seasons) -> None:
    if HOLDOUT_SEASON in seasons:
        raise HoldoutError(f"{HOLDOUT_SEASON} is the holdout: tuning on it is not allowed")


def projection_score(cfg: ModelConfig, seasons) -> float:
    guard(seasons)
    rhos = []
    for s in seasons:
        data, prior = load_with_prior(s)
        for gw in range(1, data.last_gw + 1):
            v = HistoryView.build(data, gw, prior)
            p = project(v, [gw], cfg).set_index("element")
            act = data.gws[data.gws.gw == gw].groupby("element")["total_points"].sum()
            rho, _ = projection_metrics(p["xpts"], p["n_fix"], act.to_dict())
            rhos.append(rho)
    return float(np.nanmean(rhos))


def main(argv=None) -> int:
    seasons = TUNE_SEASONS
    guard(seasons)
    t0 = time.time()
    scores = {w: projection_score(ModelConfig(w_recent=w), seasons) for w in W_GRID}
    for w, sc in scores.items():
        print(f"w_recent={w}: mean Spearman {sc:.4f}")
    w_best = max(scores, key=scores.get)
    cfg = ModelConfig(w_recent=w_best)

    results = []
    for h, hm, fg in itertools.product(HORIZONS, HIT_MARGINS, FT_GAINS):
        pol = TransferPolicy(horizon=h, hit_margin=hm, ft_gain=fg)
        strat = Strategy("model", "model", pol, cfg)
        per = {s: int(simulate(strat, s)["points"].sum()) for s in seasons}
        results.append({"horizon": h, "hit_margin": hm, "ft_gain": fg, **per,
                        "total": sum(per.values())})
        print(results[-1], f"{time.time() - t0:.0f}s")
    res = pd.DataFrame(results).sort_values("total", ascending=False)
    best = res.iloc[0]
    pol = TransferPolicy(horizon=int(best.horizon), hit_margin=float(best.hit_margin),
                         ft_gain=float(best.ft_gain))
    note = (f"tuned on {', '.join(seasons)} only; w_recent by Spearman "
            f"{scores}; policy by total points (best {int(best.total)})")
    h = write_frozen(cfg, pol, note)
    res.to_csv("backtest/results/tuning_grid.csv", index=False)
    print(res.to_string(index=False))
    print(f"frozen {h}: {cfg.w_recent=} {pol}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
