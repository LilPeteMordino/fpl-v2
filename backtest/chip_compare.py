"""Chip logic head-to-head under identical rules: v2's "best week" rule vs v1's calendar
rules, each with doubles/blanks visible 4 GWs ahead and with the final fixture list.

    python -m backtest.chip_compare [--seasons 2025-26 ...]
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
from backtest.metrics import cluster_block_bootstrap
from backtest.run import RESULTS, SEASONS, git_sha, md_table
from backtest.runner import simulate
from backtest.strategies import Strategy


def variants(cfg, pol, no_wildcard: bool = False) -> list[Strategy]:
    base = Strategy("model", "model", pol, cfg)
    cs = ("freehit", "bboost", "3xc") if no_wildcard else base.chip_set
    tag = "_noWC" if no_wildcard else ""
    mk = lambda name, rule, sight: replace(base, name=name + tag, initial_from="model",
                                           chips=True, chip_rule=rule, chip_sight=sight,
                                           chip_set=cs)
    return [base,
            mk("v2_rule_4wk", "best_week", 4), mk("v2_rule_full", "best_week", None),
            mk("v1_rule_4wk", "v1", 4), mk("v1_rule_full", "v1", None)]


def report(gw: pd.DataFrame, seasons, h: str) -> str:
    names = [n for n in gw["strategy"].unique() if n != "model"]
    tot = gw.pivot_table(index="season", columns="strategy", values="points", aggfunc="sum")
    tot.loc["Total"] = tot.sum()
    tot = tot[["model"] + names].reset_index()
    base = gw[gw["strategy"] == "model"].set_index(["season", "gw"])["points"]
    eff = []
    for n in names:
        a = gw[gw["strategy"] == n].set_index(["season", "gw"])["points"]
        d = (a - base).dropna().rename("d").reset_index()
        est, lo, hi = cluster_block_bootstrap(d)
        per = d.groupby("season")["d"].sum()
        c = gw[(gw["strategy"] == n) & gw["chip"].notna()]
        eff.append({"variant": n, **{s: per.get(s) for s in seasons},
                    "mean_per_season": est, "ci_lo": lo, "ci_hi": hi,
                    "chip_week_points": c["chip_points"].sum()})
    weeks = gw[gw["chip"].notna() & (gw["strategy"] != "model")].copy()
    weeks["chip"] = weeks["chip"].map(CHIP_NAMES)
    wide = weeks.pivot_table(index=["season", "chip"], columns="strategy", values="gw",
                             aggfunc=lambda v: ", ".join(f"GW{int(x)}" for x in sorted(v)))
    pts = weeks.pivot_table(index=["season", "chip"], columns="strategy", values="chip_points",
                            aggfunc="sum")
    md = [f"# Chip logic head-to-head, {date.today().isoformat()}", "",
          f"- code `{git_sha()}`, frozen settings `{h}`; every variant starts from the model's "
          "GW1 squad and uses the same projections, transfers and real rules (sell-on fee, "
          "chip allowance per season, hits, FT banking, autosubs).",
          "- `4wk`: doubles/blanks visible 4 GWs ahead. `full`: the final fixture list, "
          "including doubles not yet announced at the time (hindsight).",
          "- v1 rules: backtest/v1_chips.py. v2 rule: engine/opt/chips.py.", "",
          "## Season points", "", md_table(tot), "",
          "## Points added by chips (variant minus no-chip model)", "",
          "Mean per season with 95% CI (season-cluster 4-GW block bootstrap). Paths split after "
          "the first chip, so this is the whole effect. `chip_week_points` = what TC/BB/FH "
          "added in their own weeks (Wildcards excluded).", "",
          md_table(pd.DataFrame(eff)), "",
          "## Chip weeks", "", md_table(wide.reset_index()), "",
          "## Chip-week points (TC: captain points; BB: bench points; FH: vs normal team)", "",
          md_table(pts.reset_index())]
    return "\n".join(md)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seasons", nargs="*", default=SEASONS["all"])
    ap.add_argument("--no-wildcard", action="store_true", help="switch the Wildcard off")
    args = ap.parse_args(argv)
    cfg, pol, h = load_frozen()
    frames = []
    for season in args.seasons:
        init = None
        for s in variants(cfg, pol, args.no_wildcard):
            t = time.time()
            df = simulate(s, season, initial=init if s.initial_from else None)
            if s.name == "model":
                init = df.attrs["initial"]
            frames.append(df)
            print(f"  {season} {s.name:<14} {df['points'].sum():>5} pts ({time.time() - t:.0f}s)",
                  flush=True)
    gw = pd.concat(frames, ignore_index=True)
    RESULTS.mkdir(exist_ok=True)
    tag = "_no_wildcard" if args.no_wildcard else ""
    base = RESULTS / f"chip_compare_{date.today().isoformat()}{tag}"
    gw.to_csv(base.with_suffix(".gw.csv"), index=False)
    base.with_suffix(".md").write_text(report(gw, args.seasons, h), encoding="utf-8")
    print(f"wrote {base.with_suffix('.md')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
