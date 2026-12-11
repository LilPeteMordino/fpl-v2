"""Expected rank change per captain choice, simulated against the near-you sample (Step 4).

Every player gets one points draw per simulation, shared by your team and every sampled
team. Field managers keep the XI (positions 1-11) they had at the sampled deadline and captain their
highest-xPts starter. No autosubs and no teammate correlation (v1 simplifications)."""
from __future__ import annotations

from typing import Mapping

import numpy as np
import pandas as pd

from engine.rank.points import PointsTable


def simulate_rank(my_xi: list[int], candidates: list[int], my_total: int,
                  field: pd.DataFrame, field_captain: Mapping[int, int],
                  field_total: Mapping[int, float], info: pd.DataFrame, table: PointsTable,
                  scale: float, n_draws: int = 5000, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    xi_rows = field[field["position"] <= 11]          # bench boosts don't carry over
    players = sorted(set(my_xi) | set(candidates) | set(xi_rows["element"].astype(int))
                     | {int(e) for e in field_captain.values()})
    col = {e: i for i, e in enumerate(players)}
    inf = info.drop_duplicates("element").set_index("element").reindex(players)
    known = inf["position"].notna() & ~inf["unavailable"].fillna(False).astype(bool)
    draws = np.zeros((len(players), n_draws), dtype=np.float32)
    k = np.flatnonzero(known.to_numpy())
    if len(k):
        draws[k] = table.draw(inf["position"].iloc[k].tolist(),
                              inf["xpts"].iloc[k].fillna(0.0).tolist(), n_draws, rng)

    managers = sorted(field_captain)
    row = {m: i for i, m in enumerate(managers)}
    M = np.zeros((len(managers), len(players)), dtype=np.float32)
    for r in xi_rows.itertuples(index=False):
        if int(r.idx) in row:
            M[row[int(r.idx)], col[int(r.element)]] = 1.0
    for m, c in field_captain.items():
        M[row[m], col[int(c)]] += 1.0
    field_gw = M @ draws                                            # (F, n)
    ft = np.array([float(field_total.get(m, 0.0)) for m in managers], dtype=np.float32)
    now = float(np.sum(my_total > ft) + 0.5 * np.sum(my_total == ft))
    field_after = ft[:, None] + field_gw

    base = draws[[col[e] for e in my_xi]].sum(axis=0)
    out = []
    for c in candidates:
        mine = my_total + base + draws[col[c]]                      # (n,)
        after = (mine[None, :] > field_after).sum(axis=0) + 0.5 * (mine[None, :] == field_after).sum(axis=0)
        delta = (after - now) * scale
        out.append({"element": int(c), "mean": _r(delta.mean()),
                    "p10": _r(np.percentile(delta, 10)), "p90": _r(np.percentile(delta, 90))})
    return pd.DataFrame(out, columns=["element", "mean", "p10", "p90"])


def _r(v: float) -> float:
    return float(round(v / 1000.0) * 1000.0) + 0.0      # nearest 1,000; no -0.0


def pick_protect_chase(sim: pd.DataFrame, xpts: Mapping[int, float]) -> dict:
    s = sim.assign(x=sim["element"].map(lambda e: float(xpts.get(int(e), 0.0))))
    protect = int(s.sort_values(["p10", "x"], ascending=False)["element"].iat[0])
    chase = int(s.sort_values(["p90", "x"], ascending=False)["element"].iat[0])
    if chase == protect:
        return {"protect": protect, "chase": None, "recommended": "protect"}
    m = s.set_index("element")["mean"]
    return {"protect": protect, "chase": chase,
            "recommended": "chase" if m[chase] > m[protect] else "protect"}
