"""My Team (Step 6): your current 15 with numbers, fixtures, EO and a reason each. Pure."""
from __future__ import annotations

import pandas as pd

from engine.opt.milp import pick_lineup

POS_ORDER = ("GK", "DEF", "MID", "FWD")


def _opps(cell: dict) -> str:
    if not cell.get("opps"):
        return "blank"
    return "+".join(o["short"].upper() if o["home"] else o["short"].lower() for o in cell["opps"])


def reason(row: dict, rank_pos: int, cells: list[dict]) -> str:
    """One line built only from the engine's numbers and FPL's own status news."""
    rank = f"Top-3 xPts at {row['pos']}" if rank_pos <= 3 else f"#{rank_pos} xPts at {row['pos']}"
    parts = [rank + "."]
    if cells:
        parts.append("Next: " + ", ".join(_opps(c) for c in cells[:3]) + ".")
    parts.append(f"{row['xmins']:.0f} xMins.")
    if row.get("status", "a") != "a":
        parts.append(row.get("news") or "Flagged.")
    if row.get("avail_note"):
        parts.append(row["avail_note"])
    return " ".join(parts)


def my_team(squad: list[int], rows_by_id: dict, x_now: pd.DataFrame, pos: dict,
            outs: list[int], eo: dict, grid: dict, notes: list[str], gw: int) -> dict:
    xnow = (x_now[x_now["gw"] == gw].drop_duplicates("element")
            .set_index("element")["xpts"].astype(float).to_dict())
    xi, bench, _, _ = pick_lineup(squad, xnow, pos)
    cells = {t["id"]: t["cells"] for t in grid.get("teams", [])}
    by_pos: dict[str, list[float]] = {}
    for r in rows_by_id.values():
        by_pos.setdefault(r["pos"], []).append(r["xp1"])

    def card(e):
        r = rows_by_id[e]
        rank_pos = 1 + sum(1 for v in by_pos.get(r["pos"], []) if v > r["xp1"])
        nxt = cells.get(r["team_id"], [])[:5]
        o = eo.get(int(e)) or eo.get(str(int(e))) or {}
        return {**r, "next5": nxt, "rank_pos": rank_pos, "sell": e in outs,
                "eo_near": o.get("near"), "eo_top": o.get("top"),
                "reason": reason(r, rank_pos, nxt)}

    formation = {p: [] for p in POS_ORDER}
    for e in xi:
        formation[pos[e]].append(card(e))
    for p in POS_ORDER:
        formation[p].sort(key=lambda c: -c["xp1"])
    return {"xi": formation, "bench": [card(e) for e in bench], "notes": list(notes),
            "eo_available": bool(eo)}
