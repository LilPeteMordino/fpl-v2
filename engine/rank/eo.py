"""EO for the coming gameweek, estimated from the last post-deadline sample (Step 4).

Nobody's picks are visible before a deadline, so: sampled ownership is scaled by how
overall ownership has moved since the sampled deadline, and each sampled manager is
assumed to captain their highest-xPts starter. All shares are 0-1."""
from __future__ import annotations

from typing import Mapping

import pandas as pd


def predicted_captains(picks: pd.DataFrame, xpts: Mapping[int, float]) -> pd.DataFrame:
    xi = picks[picks["multiplier"] >= 1].copy()
    xi["x"] = xi["element"].map(lambda e: float(xpts.get(int(e), float("-inf"))))
    xi = xi.sort_values(["group", "idx", "x", "element"], ascending=[True, True, False, True])
    return xi.drop_duplicates(["group", "idx"])[["group", "idx", "element"]].reset_index(drop=True)


def estimate_eo(picks: pd.DataFrame, own_then: Mapping[int, float],
                own_now: Mapping[int, float], xpts: Mapping[int, float]) -> pd.DataFrame:
    caps = predicted_captains(picks, xpts)
    out = []
    for group, g in picks.groupby("group"):
        n = g["idx"].nunique()
        owned = g.groupby("element")["idx"].nunique() / n

        def trend(e):
            then, now = own_then.get(int(e)), own_now.get(int(e))
            return now / then if then and now is not None else 1.0

        scaled = pd.Series({e: min(1.0, o * trend(e)) for e, o in owned.items()}, dtype=float)
        seen_then = sum(own_then.get(int(e), 0.0) for e in owned.index)
        ratio = owned.sum() / seen_then if seen_then else 1.0
        unseen = {int(e): min(1.0, v * ratio) for e, v in own_now.items()
                  if int(e) not in owned.index}
        allown = pd.concat([scaled, pd.Series(unseen, dtype=float)])
        cap = caps[caps["group"] == group]["element"].value_counts() / n
        t = pd.DataFrame({"element": allown.index.astype(int), "group": group,
                          "owned": allown.to_numpy()})
        t["captain"] = t["element"].map(cap).fillna(0.0)
        t["eo"] = t["owned"] + t["captain"]
        out.append(t)
    if not out:
        return pd.DataFrame(columns=["element", "group", "owned", "captain", "eo"])
    return pd.concat(out, ignore_index=True)
