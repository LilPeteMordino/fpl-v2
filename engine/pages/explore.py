"""Explorer query handling (Step 6): clean URL values, filter, sort, page. Pure."""
from __future__ import annotations

import unicodedata
from typing import Mapping

SORT_KEYS = ("xp5", "xp1", "price", "own", "form5", "season_pts", "xmins", "d_xp5", "d_own",
             "name")
POSITIONS = ("GK", "DEF", "MID", "FWD")
PAGE = 50


# letters NFKD leaves whole, spelt the way people type them
PLAIN = str.maketrans({"ø": "o", "ı": "i", "ł": "l", "đ": "d", "æ": "ae", "œ": "oe", "ð": "d", "þ": "th"})


def _fold(s: str) -> str:
    """Case and accents removed: 'García' -> 'garcia', 'Groß' -> 'gross'."""
    d = unicodedata.normalize("NFKD", s.casefold().translate(PLAIN))
    return "".join(c for c in d if not unicodedata.combining(c))


def _clean(rows: list[dict], params: Mapping[str, str]) -> dict:
    get = lambda k: str(params.get(k) or "").strip()  # noqa: E731
    sort = get("sort") if get("sort") in SORT_KEYS else "xp5"
    default_dir = "asc" if sort == "name" else "desc"
    try:
        n = int(get("n") or PAGE)
    except ValueError:
        n = PAGE
    n = max(PAGE, -(-n // PAGE) * PAGE)
    try:
        cap = float(get("max")) if get("max") else None
        cap = cap if cap is not None and 0 < cap < 100 else None
    except ValueError:
        cap = None
    teams = {r["team"] for r in rows}
    return {"sort": sort, "order": get("order") if get("order") in ("asc", "desc") else default_dir,
            "pos": get("pos") if get("pos") in POSITIONS else "",
            "team": get("team") if get("team") in teams else "",
            "max": f"{cap:g}" if cap is not None else "", "q": get("q")[:40],
            "avail": "1" if get("avail") == "1" else "", "n": n}


def explore(rows: list[dict], params: Mapping[str, str]) -> tuple[list[dict], dict]:
    """(rows to show, cleaned state). Unknown or invalid values fall back to the defaults."""
    st = _clean(rows, params)
    out = rows
    if st["pos"]:
        out = [r for r in out if r["pos"] == st["pos"]]
    if st["team"]:
        out = [r for r in out if r["team"] == st["team"]]
    if st["max"]:
        out = [r for r in out if r["price"] <= round(float(st["max"]) * 10)]
    if st["q"]:
        out = [r for r in out if _fold(st["q"]) in _fold(r["name"])]
    if st["avail"]:
        out = [r for r in out if r["avail"]]
    key = st["sort"]
    have = [r for r in out if r.get(key) is not None]
    have.sort(key=lambda r: r["name"].lower())
    have.sort(key=lambda r: r[key].lower() if key == "name" else r[key], reverse=st["order"] == "desc")
    out = have + [r for r in out if r.get(key) is None]
    st["total"] = len(out)
    st["more"] = len(out) > st["n"]
    return out[:st["n"]], st
