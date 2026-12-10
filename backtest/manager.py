"""Your own FPL seasons as a baseline, from the entry history saved by the pipeline.

FPL's public history gives season totals for past seasons (no gameweeks, no chip weeks), and
gameweek points plus chip weeks for the current season only."""
from __future__ import annotations

import gzip
import json
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

CHIP_NAMES = {"3xc": "Triple Captain", "bboost": "Bench Boost", "freehit": "Free Hit",
              "wildcard": "Wildcard"}


@dataclass
class ManagerHistory:
    season_totals: dict = field(default_factory=dict)   # "2023-24" -> (points, rank)
    current_season: str | None = None
    current_gws: pd.DataFrame | None = None              # gw, points (net of hits), chip
    source: str | None = None


def _latest_history(data_root: Path) -> Path | None:
    files = sorted(Path(data_root).glob("raw/*/*/history.json.gz"),
                   key=lambda p: p.parent.name)
    return files[-1] if files else None


def load_manager(data_root: str | Path = "data") -> ManagerHistory:
    path = _latest_history(Path(data_root))
    if path is None:
        return ManagerHistory()
    d = json.load(gzip.open(path))
    totals = {p["season_name"].replace("/", "-"): (int(p["total_points"]), int(p["rank"]))
              for p in d.get("past", [])}
    season = path.parent.parent.name
    chips = {c["event"]: c["name"] for c in d.get("chips", [])}
    cur = pd.DataFrame([{"gw": e["event"],
                         "points": e["points"] - e["event_transfers_cost"],
                         "total": e["total_points"], "overall_rank": e["overall_rank"],
                         "chip": chips.get(e["event"])} for e in d.get("current", [])])
    return ManagerHistory(totals, season, cur, str(path))


def manager_table(gw: pd.DataFrame, mh: ManagerHistory) -> pd.DataFrame:
    """Season totals: model (no chips), model with chips, you. Same GWs for the current
    season (you can only be compared on weeks that have been played)."""
    rows = []
    for season in sorted(gw["season"].unique()):
        g = gw[gw["season"] == season]
        you, rank = mh.season_totals.get(season, (None, None))
        gws = g["gw"].max()
        if season == mh.current_season and mh.current_gws is not None and len(mh.current_gws):
            gws = min(gws, int(mh.current_gws["gw"].max()))
            you = int(mh.current_gws[mh.current_gws["gw"] <= gws]["points"].sum())
            rank = int(mh.current_gws[mh.current_gws["gw"] == gws]["overall_rank"].iat[0])
        g = g[g["gw"] <= gws]
        pts = g.groupby("strategy")["points"].sum()
        rows.append({"season": season, "gws": int(gws),
                     "model": pts.get("model"), "model_chips": pts.get("model_chips"),
                     "you": you, "your_rank": rank,
                     "model_minus_you": None if you is None else pts.get("model") - you,
                     "model_chips_minus_you": None if you is None
                     else pts.get("model_chips") - you})
    return pd.DataFrame(rows)


def chip_weeks(gw: pd.DataFrame, mh: ManagerHistory) -> pd.DataFrame:
    """One row per chip played: the tool's (model_chips) and yours where known."""
    t = gw[(gw["strategy"] == "model_chips") & gw["chip"].notna()]
    rows = [{"season": r.season, "who": "tool", "gw": int(r.gw),
             "chip": CHIP_NAMES.get(r.chip, r.chip),
             "projected_gain": r.chip_gain_proj, "chip_points": r.chip_points,
             "gw_points": int(r.points)} for r in t.itertuples()]
    if mh.current_gws is not None and len(mh.current_gws):
        for r in mh.current_gws[mh.current_gws["chip"].notna()].itertuples():
            rows.append({"season": mh.current_season, "who": "you", "gw": int(r.gw),
                         "chip": CHIP_NAMES.get(r.chip, r.chip), "projected_gain": None,
                         "chip_points": None, "gw_points": int(r.points)})
    out = pd.DataFrame(rows)
    return out.sort_values(["season", "gw", "who"]) if len(out) else out
