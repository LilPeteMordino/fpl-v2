"""Summaries and the season-cluster block bootstrap."""
from __future__ import annotations

import numpy as np
import pandas as pd

REGIME = {"2023-24": "pre_defcon", "2024-25": "pre_defcon", "2025-26": "defcon",
          "2026-27": "defcon"}


def summarise(gw: pd.DataFrame) -> pd.DataFrame:
    """One row per season x strategy, plus regime and pooled rows."""
    def agg(d):
        return pd.Series({
            "gws": d["gw"].nunique(),
            "points": d["points"].sum(),
            "pts_per_gw": d["points"].mean(),
            "hits_pts": d["hits"].sum(),
            "transfers_per_gw": d["transfers"].mean(),
            "captain_pts": d["captain_points"].sum(),
            "GK": d["pts_GK"].sum(), "DEF": d["pts_DEF"].sum(),
            "MID": d["pts_MID"].sum(), "FWD": d["pts_FWD"].sum(),
            "spearman": d["spearman"].mean(), "p_at_20": d["p_at_20"].mean(),
        })
    gw = gw.assign(regime=gw["season"].map(REGIME))
    per_season = gw.groupby(["season", "strategy"]).apply(agg, include_groups=False) \
        .reset_index().assign(level="season")
    per_regime = gw.groupby(["regime", "strategy"]).apply(agg, include_groups=False) \
        .reset_index().rename(columns={"regime": "season"}).assign(level="regime")
    pooled = gw.groupby("strategy").apply(agg, include_groups=False).reset_index() \
        .assign(season="POOLED", level="pooled")
    out = pd.concat([per_season, per_regime, pooled], ignore_index=True)
    model = out[out["strategy"] == "model"].set_index("season")["points"]
    out["gap_model_minus_this"] = out["season"].map(model) - out["points"]
    return out


def cluster_block_bootstrap(diff: pd.DataFrame, n_boot: int = 2000, block: int = 4,
                            seed: int = 7) -> tuple[float, float, float]:
    """diff: columns season, gw, d (paired per-GW difference).
    Resample seasons, then 4-GW blocks within each; statistic = mean per-season total.
    Returns (estimate, lo95, hi95)."""
    rng = np.random.default_rng(seed)
    seasons = sorted(diff["season"].unique())
    by = {s: diff[diff["season"] == s].sort_values("gw")["d"].to_numpy() for s in seasons}
    est = np.mean([v.sum() for v in by.values()])
    stats = np.empty(n_boot)
    for b in range(n_boot):
        totals = []
        for s in rng.choice(seasons, size=len(seasons), replace=True):
            v = by[s]
            nb = int(np.ceil(len(v) / block))
            starts = rng.integers(0, max(1, len(v) - block + 1), size=nb)
            sample = np.concatenate([v[i:i + block] for i in starts])[:len(v)]
            totals.append(sample.sum())
        stats[b] = np.mean(totals)
    return float(est), float(np.percentile(stats, 2.5)), float(np.percentile(stats, 97.5))
