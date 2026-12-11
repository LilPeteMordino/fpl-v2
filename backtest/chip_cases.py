"""Chip case studies (brief 6a.5) on the two-set seasons, using the live chip configuration:
the "best week" rule, the final fixture list, wildcard off (you decide it).

    python -m backtest.chip_cases [--seasons 2025-26 2026-27]

Each season has a handful of chip weeks, so these are case studies, not statistics.
"""
from __future__ import annotations

import argparse
import sys
import time
from dataclasses import replace
from datetime import date

import pandas as pd

from backtest.frozen import load_frozen
from backtest.manager import CHIP_NAMES
from backtest.run import RESULTS, git_sha, md_table
from backtest.runner import simulate
from backtest.strategies import Strategy

SEASONS = ["2025-26", "2026-27"]


def live_variant(cfg, pol) -> Strategy:
    base = Strategy("model", "model", pol, cfg)
    return replace(base, name="live_chips", initial_from="model", chips=True,
                   chip_rule="best_week", chip_sight=None, chip_set=("freehit", "bboost", "3xc"))


def cases(gw: pd.DataFrame) -> pd.DataFrame:
    c = gw[gw["chip"].notna()].copy()
    out = pd.DataFrame({"season": c["season"], "chip": c["chip"].map(CHIP_NAMES).fillna(c["chip"]),
                        "gw": c["gw"].astype(int),
                        "projected": c["chip_gain_proj"].astype(float).round(1),
                        "actual": c["chip_points"]})
    out["actual_minus_projected"] = (out["actual"] - out["projected"]).round(1)
    return out.reset_index(drop=True)


def report(gw: pd.DataFrame, seasons, h: str) -> str:
    tot = gw.pivot_table(index="season", columns="strategy", values="points", aggfunc="sum")
    tot["difference"] = tot["live_chips"] - tot["model"]
    live = gw[gw["strategy"] == "live_chips"]
    played = live.groupby("season")["gw"].max()
    md = [f"# Chip case studies, {date.today().isoformat()}", "",
          f"- code `{git_sha()}`, frozen settings `{h}`. Seasons: {', '.join(seasons)} "
          "(2026-27 to date: holdout, frozen settings only).",
          "- Live configuration: the \"best week\" rule (engine/opt/chips.py), the final fixture "
          "list, wildcard off. Both runs start from the same GW1 squad.",
          "- **Case studies, not statistics**: a season has three chip weeks per half.",
          "- `projected` = what the rule expected the chip to add that week; `actual` = what it "
          "added (TC: captain points; BB: bench points; FH: vs the normal team).", "",
          "## Season points", "", md_table(tot.reset_index()), "",
          "## Every chip played", "", md_table(cases(live)), "",
          f"GWs scored: {', '.join(f'{s} to GW{int(g)}' for s, g in played.items())}."]
    return "\n".join(md)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seasons", nargs="*", default=SEASONS)
    args = ap.parse_args(argv)
    cfg, pol, h = load_frozen()
    frames = []
    for season in args.seasons:
        t = time.time()
        base = simulate(Strategy("model", "model", pol, cfg), season)
        live = simulate(live_variant(cfg, pol), season, initial=base.attrs["initial"])
        frames += [base, live]
        print(f"  {season}: model {base['points'].sum()}, live chips {live['points'].sum()} "
              f"({time.time() - t:.0f}s)", flush=True)
    gw = pd.concat(frames, ignore_index=True)
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"chip_cases_{date.today().isoformat()}.md"
    path.write_text(report(gw, args.seasons, h), encoding="utf-8")
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
