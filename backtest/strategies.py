"""The model and the three baselines, all expressed as: a projector + a transfer policy +
a captain rule. Projectors only ever receive a HistoryView."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from engine.model.config import ModelConfig
from engine.model.project import project
from engine.opt.milp import TransferPolicy
from engine.view import HistoryView


@dataclass(frozen=True)
class Strategy:
    name: str
    projector: str = "model"            # model | ppg | last3
    policy: TransferPolicy = field(default_factory=TransferPolicy)
    model_cfg: ModelConfig = field(default_factory=ModelConfig)
    captain_rule: str = "xpts"          # xpts | ppg
    initial_from: str | None = None     # reuse another strategy's GW1 squad
    chips: bool = False                 # play chips
    chip_rule: str = "best_week"        # best_week (engine/opt/chips.py) | v1 (backtest/v1_chips)
    chip_sight: int | None = 4          # GWs of doubles/blanks visible; None = final fixture list
    chip_set: tuple = ("wildcard", "freehit", "bboost", "3xc")   # chips the strategy may play


def fixture_counts(view: HistoryView, gws) -> pd.DataFrame:
    r = view.roster()[["element", "team"]]
    s = view.schedule(gws)
    tf = pd.concat([s[["gw", "team_h"]].rename(columns={"team_h": "team"}),
                    s[["gw", "team_a"]].rename(columns={"team_a": "team"})])
    n = tf.groupby(["team", "gw"]).size().rename("n").reset_index()
    out = r.merge(n, on="team", how="left")
    piv = out.pivot_table(index="element", columns="gw", values="n", aggfunc="sum")
    return piv.reindex(index=r["element"], columns=list(gws)).fillna(0)


def _prior_ppg(view: HistoryView) -> pd.Series:
    if view.prior is None:
        return pd.Series(dtype=float)
    p = view.prior
    by = p.groupby("code").agg(pts=("total_points", "sum"), n=("fixture", "size"))
    return by["pts"] / by["n"].replace(0, np.nan)  # points per team match


def season_ppg(view: HistoryView) -> pd.Series:
    """Points per team match (= PPG x start rate in spirit: blanks/benchings count)."""
    r = view.roster().set_index("element")
    past = view.past
    if len(past):
        g = past.groupby("element").agg(pts=("total_points", "sum"), n=("fixture", "size"))
        cur = (g["pts"] / g["n"]).reindex(r.index)
    else:
        cur = pd.Series(np.nan, index=r.index)
    prior = _prior_ppg(view).reindex(r["code"]).set_axis(r.index)
    return cur.fillna(prior).fillna(0.0)


def last3_ppg(view: HistoryView) -> pd.Series:
    r = view.roster().set_index("element")
    lo = view.before_gw - 3
    recent = view.past[view.past["gw"] >= lo]
    if view.before_gw <= 3 or not len(recent):
        return season_ppg(view)
    pts = recent.groupby("element")["total_points"].sum() / 3
    return pts.reindex(r.index).fillna(0.0)


def projections(strategy: Strategy, view: HistoryView, gws) -> pd.DataFrame:
    """element x gw matrix of projected points."""
    gws = list(gws)
    if strategy.projector == "model":
        p = project(view, gws, strategy.model_cfg)
        return p.pivot(index="element", columns="gw", values="xpts").reindex(columns=gws)
    rate = season_ppg(view) if strategy.projector == "ppg" else last3_ppg(view)
    n = fixture_counts(view, gws)
    return n.mul(rate.reindex(n.index).fillna(0.0), axis=0)


def default_strategies(model_cfg: ModelConfig, policy: TransferPolicy) -> list[Strategy]:
    greedy = TransferPolicy(horizon=1, decay=1.0, hit_margin=0, ft_gain=0.0,
                            max_transfers=1, allow_hits=False)
    return [
        Strategy("model", "model", policy, model_cfg),
        Strategy("model_chips", "model", policy, model_cfg, initial_from="model", chips=True),
        Strategy("B1_do_nothing", "model",
                 TransferPolicy(**{**policy.__dict__, "max_transfers": 0}), model_cfg,
                 initial_from="model"),
        Strategy("B2_ppg_x_starts", "ppg", greedy),
        Strategy("B3_last3_chaser", "last3", greedy),
    ]
