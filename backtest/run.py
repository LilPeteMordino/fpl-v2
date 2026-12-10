"""Walk-forward backtest: model vs the three baselines, per season and per regime.

    python -m backtest.run --regime defcon|pre_defcon|all [--seasons 2025-26 ...]
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

from backtest.frozen import load_frozen
from backtest.metrics import REGIME, summarise
from backtest.runner import simulate
from backtest.strategies import default_strategies

RESULTS = Path(__file__).parent / "results"
SEASONS = {"defcon": ["2025-26", "2026-27"], "pre_defcon": ["2023-24", "2024-25"],
           "all": ["2023-24", "2024-25", "2025-26", "2026-27"]}


def git_sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                              text=True).stdout.strip() or "nogit"
    except OSError:
        return "nogit"


def run_all(seasons, strategies, log=print) -> pd.DataFrame:
    frames = []
    for season in seasons:
        initials = {}
        for s in strategies:
            t = time.time()
            init = initials.get(s.initial_from) if s.initial_from else None
            df = simulate(s, season, initial=init)
            initials[s.name] = df.attrs["initial"]
            frames.append(df)
            log(f"  {season} {s.name:<16} {df['points'].sum():>5} pts "
                f"({df['gw'].max()} GWs, {time.time() - t:.0f}s)")
    return pd.concat(frames, ignore_index=True)


def fmt_table(summary: pd.DataFrame) -> str:
    cols = ["season", "strategy", "gws", "points", "pts_per_gw", "gap_model_minus_this",
            "hits_pts", "transfers_per_gw", "captain_pts", "GK", "DEF", "MID", "FWD",
            "spearman", "p_at_20"]
    t = summary[cols].copy()
    for c in ("pts_per_gw", "transfers_per_gw", "spearman", "p_at_20"):
        t[c] = t[c].map(lambda v: f"{v:.2f}")
    for c in ("points", "gap_model_minus_this", "hits_pts", "captain_pts", "GK", "DEF", "MID",
              "FWD", "gws"):
        t[c] = t[c].map(lambda v: f"{v:.0f}")
    head = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    return head + "\n".join("| " + " | ".join(map(str, r)) + " |" for r in t.to_numpy())


def write_report(gw: pd.DataFrame, summary: pd.DataFrame, regime: str, frozen_hash: str,
                 extra: str = "") -> Path:
    RESULTS.mkdir(exist_ok=True)
    stamp = date.today().isoformat()
    base = RESULTS / f"{stamp}_{regime}"
    gw.to_csv(base.with_suffix(".gw.csv"), index=False)
    summary.to_csv(base.with_suffix(".csv"), index=False)
    md = [f"# Backtest: regime `{regime}`, {stamp}",
          "",
          f"- code `{git_sha()}`, frozen settings `{frozen_hash}`, "
          f"run {datetime.now(timezone.utc):%Y-%m-%d %H:%M}Z",
          "- Holdout: 2026-27 is scored with frozen settings only (never tuned on).",
          "- No chips for any strategy (Step 2 design).",
          "- `gap_model_minus_this` = model points minus this row's points (same season/level).",
          "",
          "## By season, regime and pooled", "",
          fmt_table(summary), ""]
    if extra:
        md += [extra, ""]
    base.with_suffix(".md").write_text("\n".join(md), encoding="utf-8")
    return base.with_suffix(".md")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--regime", choices=list(SEASONS), default="defcon")
    ap.add_argument("--seasons", nargs="*")
    args = ap.parse_args(argv)
    cfg, pol, h = load_frozen()
    seasons = args.seasons or SEASONS[args.regime]
    print(f"backtest {seasons} frozen={h} cfg={cfg} policy={pol}")
    gw = run_all(seasons, default_strategies(cfg, pol))
    summary = summarise(gw)
    path = write_report(gw, summary, args.regime if not args.seasons else "custom", h)
    print(f"wrote {path}")
    view = summary[summary["level"] != "season"][["season", "strategy", "points",
                                                  "gap_model_minus_this"]]
    print(view.to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
