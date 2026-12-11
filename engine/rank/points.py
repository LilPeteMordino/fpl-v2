"""Empirical gameweek points distributions by position and xPts band (Step 4).

Built once from the pre-holdout seasons: for every player-gameweek, the frozen model's
xPts (as the harness computes it, walk-forward) and the points actually scored. The rank
simulation draws from it; the differential finder reads haul chances from it.

    python -m engine.rank.points      rebuild engine/rank/points_table.parquet
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Sequence

import numpy as np
import pandas as pd

BAND = 0.5
SEASONS = ("2023-24", "2024-25", "2025-26")      # never the 2026-27 holdout
TABLE_PATH = Path(__file__).parent / "points_table.parquet"


def band_of(xpts: float) -> int:
    return int(math.floor(xpts / BAND))


class PointsTable:
    def __init__(self, df: pd.DataFrame):
        self.df = df
        self._bands: dict[tuple[str, int], tuple[np.ndarray, np.ndarray]] = {}
        self._range: dict[str, tuple[int, int]] = {}
        for (pos, band), g in df.groupby(["position", "band"]):
            w = g["n"].to_numpy(dtype=float)
            self._bands[(pos, int(band))] = (g["points"].to_numpy(dtype=int), w / w.sum())
        for pos, g in df.groupby("position"):
            self._range[pos] = (int(g["band"].min()), int(g["band"].max()))

    def _key(self, position: str, xpts: float) -> tuple[str, int]:
        lo, hi = self._range[position]
        b = min(max(band_of(xpts), lo), hi)
        while (position, b) not in self._bands and b > lo:     # gaps inside the range
            b -= 1
        return position, b

    def draw(self, positions: Sequence[str], xpts: Sequence[float], n_draws: int,
             rng: np.random.Generator) -> np.ndarray:
        out = np.zeros((len(positions), n_draws), dtype=np.int16)
        keys = [self._key(p, float(x)) for p, x in zip(positions, xpts)]
        for key in dict.fromkeys(keys):
            rows = [i for i, k in enumerate(keys) if k == key]
            pts, prob = self._bands[key]
            out[rows] = rng.choice(pts, size=(len(rows), n_draws), p=prob)
        return out

    def haul_prob(self, position: str, xpts: float, threshold: int = 10) -> float:
        pts, prob = self._bands[self._key(position, xpts)]
        return float(prob[pts >= threshold].sum())


def load_points_table(path: Path = TABLE_PATH) -> PointsTable:
    return PointsTable(pd.read_parquet(path))


def build_points_table(seasons=SEASONS) -> pd.DataFrame:
    from backtest.frozen import load_frozen
    from engine.history import load_season, previous_season
    from engine.model.project import project
    from engine.rules import RULES
    from engine.view import HistoryView

    assert "2026-27" not in seasons, "the 2026-27 holdout must not shape the rank layer"
    cfg, _, _ = load_frozen()
    rows = []
    for season in seasons:
        data = load_season(season)
        prev = previous_season(season)
        prior = load_season(prev) if prev in RULES else None
        actual = data.gws.groupby(["gw", "element"])["total_points"].sum()
        for gw in range(1, data.last_gw + 1):
            view = HistoryView.build(data, gw, prior)
            pos = view.roster().set_index("element")["position"]
            p = project(view, [gw], cfg).groupby("element")["xpts"].sum()
            a = actual.xs(gw, level="gw") if gw in actual.index.get_level_values(0) else None
            for e, x in p.items():
                if e not in pos.index:
                    continue
                pts = int(a.get(e, 0)) if a is not None else 0
                rows.append((season, gw, pos[e], float(x), pts))
    pg = pd.DataFrame(rows, columns=["season", "gw", "position", "xpts", "points"])
    pg["band"] = pg["xpts"].map(band_of)
    t = pg.groupby(["position", "band", "points"]).size().rename("n").reset_index()
    t["seasons"] = ",".join(seasons)
    t.attrs["player_gws"] = pg
    return t


def main() -> int:
    t = build_points_table()
    pg = t.attrs.pop("player_gws")
    t.to_parquet(TABLE_PATH, index=False)
    print(f"{len(pg):,} player-gameweeks -> {len(t)} rows, written to {TABLE_PATH.name}")
    for pos, g in pg.groupby("position"):
        print(f"  {pos}: bands {g['band'].min()}..{g['band'].max()}, mean xpts "
              f"{g['xpts'].mean():.2f}, mean actual {g['points'].mean():.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
