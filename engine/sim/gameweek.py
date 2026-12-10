"""Score one gameweek for a picked team: autosubs, captain/vice, multipliers."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

MIN_FORMATION = {"GK": 1, "DEF": 3, "MID": 2, "FWD": 1}


@dataclass
class GwResult:
    points: int                  # before hits
    captain: int                 # who actually got the armband effect (or None)
    captain_points: int          # captain's base points (the extra points earned)
    xi: list                     # final XI after autosubs
    autosubs: list               # (out, in)
    by_position: dict            # base points of the final XI per position (+captain extra)


def _valid(xi, positions) -> bool:
    c = Counter(positions[e] for e in xi)
    return all(c.get(p, 0) >= n for p, n in MIN_FORMATION.items()) and c.get("GK", 0) == 1


def score_gameweek(lineup, bench, captain, vice, points: dict, minutes: dict,
                   positions: dict, captain_multiplier: int = 2,
                   bench_boost: bool = False) -> GwResult:
    """lineup: 11 elements. bench: 4 elements, bench[0] must be the reserve GK.
    points/minutes: GW totals per element (sum over a double GW; missing = 0)."""
    if len(lineup) != 11 or len(bench) != 4:
        raise ValueError("need 11 starters and 4 bench players")
    if not _valid(lineup, positions):
        raise ValueError("invalid starting formation")
    xi = list(lineup)
    subs = []
    if not bench_boost:
        used = set()
        for starter in list(xi):
            if minutes.get(starter, 0) > 0:
                continue
            for b in bench:
                if b in used or minutes.get(b, 0) <= 0:
                    continue
                if (positions[starter] == "GK") != (positions[b] == "GK"):
                    continue
                trial = [b if e == starter else e for e in xi]
                if _valid(trial, positions):
                    xi = trial
                    used.add(b)
                    subs.append((starter, b))
                    break
    counted = xi + (list(bench) if bench_boost else [])
    base = {e: int(points.get(e, 0)) for e in counted}
    cap = None
    if captain in xi and minutes.get(captain, 0) > 0:
        cap = captain
    elif vice in xi and minutes.get(vice, 0) > 0:
        cap = vice
    total = sum(base.values())
    by_pos = Counter()
    for e, p in base.items():
        by_pos[positions[e]] += p
    cap_pts = 0
    if cap is not None:
        cap_pts = base[cap]
        total += cap_pts * (captain_multiplier - 1)
        by_pos[positions[cap]] += cap_pts * (captain_multiplier - 1)
    return GwResult(total, cap, cap_pts, xi, subs, dict(by_pos))
