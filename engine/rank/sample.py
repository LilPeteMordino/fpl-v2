"""Pure helpers for the post-deadline ownership sample (no I/O).

Stored rows keep no manager identity: no entry id, no names. `idx` is a per-group index."""
from __future__ import annotations

import numpy as np
import pandas as pd

PER_PAGE = 50
HALF_WIDTH = 500_000
TOP_PAGES = (1, 200)
STORED_COLS = ("group", "idx", "rank", "total", "element", "position", "multiplier", "chip")


def band_pages(rank: int | None, half_width: int = HALF_WIDTH,
               per_page: int = PER_PAGE) -> tuple[int, int] | None:
    """Inclusive page range covering ranks [rank - half_width, rank + half_width].
    Page p holds ranks (p-1)*per_page+1 .. p*per_page."""
    if rank is None:
        return None
    lo = max(1, rank - half_width)
    hi = rank + half_width
    return (lo - 1) // per_page + 1, (hi - 1) // per_page + 1


def draw_pages(lo: int, hi: int, n: int, seed: int) -> list[int]:
    pages = np.arange(lo, hi + 1)
    if len(pages) <= n:
        return pages.tolist()
    rng = np.random.default_rng(seed)
    return sorted(int(p) for p in rng.choice(pages, size=n, replace=False))


def picks_rows(group: str, idx: int, rank: int, total: int, picks_payload: dict) -> list[dict]:
    """`total` is stored as the total BEFORE the sampled GW's points (net of its hits):
    entry_history total_points - points. Standings totals may or may not include GW n
    yet, depending on when the sample runs; this doesn't. Falls back to `total`."""
    chip = picks_payload.get("active_chip") or None
    eh = picks_payload.get("entry_history") or {}
    if "total_points" in eh and "points" in eh:
        total = int(eh["total_points"]) - int(eh["points"])
    return [{"group": group, "idx": idx, "rank": int(rank), "total": int(total),
             "element": int(p["element"]), "position": int(p["position"]),
             "multiplier": int(p["multiplier"]), "chip": chip}
            for p in picks_payload["picks"]]


def eo_table(picks: pd.DataFrame) -> pd.DataFrame:
    """Per group and element: owned share, captain share and EO (sum of multipliers per
    manager). Bench = 0, captain = 2, triple captain = 3. Shares are 0-1."""
    managers = picks.groupby("group")["idx"].nunique()
    g = picks.groupby(["group", "element"])
    out = pd.DataFrame({
        "owned": g["idx"].nunique(),
        "captain": g["multiplier"].apply(lambda m: int((m >= 2).sum())),
        "eo": g["multiplier"].sum(),
    }).reset_index()
    n = out["group"].map(managers)
    for c in ("owned", "captain", "eo"):
        out[c] = out[c] / n
    return out
