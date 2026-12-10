"""Turn one feature off and measure the paired points difference.

    python -m backtest.ablate --feature availability|xmins|fixture|defcon|captaincy|transfer_policy
                              [--regime all|defcon|pre_defcon]
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import replace

import pandas as pd

from backtest.frozen import load_frozen
from backtest.metrics import cluster_block_bootstrap
from backtest.run import RESULTS, SEASONS
from backtest.runner import simulate
from backtest.strategies import Strategy
from engine.opt.milp import TransferPolicy

FEATURES = ("availability", "xmins", "fixture", "defcon", "captaincy", "transfer_policy")


def ablated(model: Strategy, feature: str) -> Strategy:
    cfg, pol = model.model_cfg, model.policy
    if feature == "availability":
        return replace(model, name="no_availability", model_cfg=cfg.with_(availability="off"))
    if feature == "xmins":
        return replace(model, name="no_xmins", model_cfg=cfg.with_(xmins=False))
    if feature == "fixture":
        return replace(model, name="no_fixture_adj", model_cfg=cfg.with_(fixture_adj=False))
    if feature == "defcon":
        return replace(model, name="no_defcon", model_cfg=cfg.with_(defcon=False))
    if feature == "captaincy":
        return replace(model, name="captain_by_ppg", captain_rule="ppg")
    if feature == "transfer_policy":
        return replace(model, name="naive_1ft", policy=TransferPolicy(
            horizon=1, decay=1.0, hit_margin=0, ft_gain=0.0, max_transfers=1, allow_hits=False))
    raise ValueError(feature)


def ablate(feature: str, seasons, log=print) -> tuple[pd.DataFrame, tuple]:
    cfg, pol, _ = load_frozen()
    model = Strategy("model", "model", pol, cfg)
    alt = ablated(model, feature)
    rows = []
    for s in seasons:
        a = simulate(model, s)
        b = simulate(alt, s, initial=a.attrs["initial"] if feature != "transfer_policy" else None)
        d = a[["season", "gw", "points"]].merge(b[["gw", "points"]], on="gw",
                                                 suffixes=("_model", "_off"))
        d["d"] = d["points_model"] - d["points_off"]
        rows.append(d)
        log(f"  {s}: model {a.points.sum()} vs {alt.name} {b.points.sum()} "
            f"-> feature adds {d['d'].sum():+.0f}")
    diff = pd.concat(rows, ignore_index=True)
    return diff, cluster_block_bootstrap(diff)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--feature", choices=FEATURES + ("all",), required=True)
    ap.add_argument("--regime", choices=list(SEASONS), default="all")
    args = ap.parse_args(argv)
    feats = FEATURES if args.feature == "all" else (args.feature,)
    seasons = SEASONS[args.regime]
    lines = ["| feature | per season (model minus feature-off) | mean/season | 95% CI |",
             "|---|---|---|---|"]
    for f in feats:
        print(f"ablate {f} on {seasons}")
        diff, (est, lo, hi) = ablate(f, seasons)
        per = ", ".join(f"{s} {v:+.0f}" for s, v in diff.groupby("season")["d"].sum().items())
        lines.append(f"| {f} | {per} | {est:+.1f} | [{lo:+.1f}, {hi:+.1f}] |")
        print(lines[-1])
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"ablation_{args.regime}_{'_'.join(feats) if len(feats) < 6 else 'all'}.md"
    out.write_text("# Ablations (paired, season-cluster + 4-GW block bootstrap)\n\n"
                   + "\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
