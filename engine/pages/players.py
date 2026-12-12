"""Explorer rows and the player page (Step 6). Pure: frames in, JSON-ready dicts out."""
from __future__ import annotations

import math

import pandas as pd

POS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}
SPARK_GWS = 8
FORM_GWS = 5


def minutes_label(xmins: float) -> str:
    if xmins >= 80:
        return "nailed"
    if xmins >= 60:
        return "likely"
    if xmins >= 30:
        return "rotation risk"
    return "doubtful"


def _num(v, default=0.0) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return default if math.isnan(f) else f


def _per_round(hist: pd.DataFrame, gw: int) -> pd.DataFrame:
    """element x round, points summed (doubles), finished rounds only (< gw)."""
    h = hist[hist["round"].astype(int) < gw]
    if not len(h):
        return pd.DataFrame()
    return h.groupby(["element", "round"])["total_points"].sum().unstack()


def results_gw(hist: pd.DataFrame, gw: int) -> int:
    """The newest gameweek with results: gw - 1, or earlier while that one is being played."""
    r = hist["round"].astype(int) if len(hist) else pd.Series(dtype=int)
    r = r[r < gw]
    return int(r.max()) if len(r) else gw - 1


def avail_note(by_gw) -> str:
    """The first week's loan rule, override or note, from [(gw, avail_note)]. FPL's own flags
    are left out: the pages already show its news."""
    for gw, note in by_gw:
        said = [x for x in (note or "").split("; ")]
        start = next((i for i, x in enumerate(said)
                      if x.startswith(("your override", "your note", "can't face"))), None)
        if start is not None:
            return f"GW{int(gw)}: " + "; ".join(said[start:])
    return ""


def player_rows(players: pd.DataFrame, prev_players: pd.DataFrame | None, hist: pd.DataFrame,
                x_now: pd.DataFrame, x5_prev: pd.Series, teams: pd.DataFrame,
                gw: int) -> list[dict]:
    short = dict(zip(teams["id"].astype(int), teams["short_name"]))
    per = _per_round(hist, gw)
    done = results_gw(hist, gw)
    xp = x_now.pivot_table(index="element", columns="gw", values="xpts", aggfunc="first")
    xm = x_now[x_now["gw"] == gw].drop_duplicates("element").set_index("element")["xmins"]
    notes: dict[int, list] = {}
    if "avail_note" in x_now:
        for r in x_now[x_now["avail_note"].fillna("") != ""].sort_values("gw").itertuples():
            notes.setdefault(int(r.element), []).append((r.gw, r.avail_note))
    prev = (prev_players.set_index("id") if prev_players is not None and len(prev_players)
            else None)
    out = []
    for p in players.itertuples(index=False):
        e = int(p.id)
        pts = per.loc[e].dropna() if e in per.index else pd.Series(dtype=float)
        pts.index = pts.index.astype(int)
        spark_ix = [g for g in pts.index if g > done - SPARK_GWS]
        form_ix = [g for g in pts.index if g > done - FORM_GWS]
        last = float(pts.get(done, 0.0))
        before = float(pts.get(done - 1, 0.0))
        xp1 = _num(xp.at[e, gw]) if e in xp.index and gw in xp.columns else 0.0
        xp5 = float(xp.loc[e].fillna(0).sum()) if e in xp.index else 0.0
        xmins = _num(xm.get(e, 0.0))
        own = _num(p.selected_by_percent)
        d_price = d_own = 0
        if prev is not None and e in prev.index:
            d_price = int(p.now_cost) - int(prev.at[e, "now_cost"])
            was = prev.at[e, "selected_by_percent"]
            d_own = 0 if pd.isna(was) else round(own - _num(was), 2)
        prev_x5 = x5_prev.get(e) if x5_prev is not None else None
        out.append({
            "id": e, "name": str(p.web_name), "team": short.get(int(p.team), "?"),
            "team_id": int(p.team), "pos": POS.get(int(p.element_type), "?"),
            "price": int(p.now_cost), "own": own, "status": str(p.status),
            "news": "" if p.news is None or (isinstance(p.news, float)) else str(p.news),
            "xp1": round(xp1, 2), "xp5": round(xp5, 2), "xmins": round(xmins, 1),
            "mins_label": minutes_label(xmins),
            "form5": int(sum(pts[g] for g in form_ix)), "season_pts": int(p.total_points),
            "last_pts": int(last), "spark": [int(pts[g]) for g in spark_ix],
            "d_price": d_price, "d_own": d_own,
            "d_xp5": None if prev_x5 is None or pd.isna(prev_x5) else round(xp5 - float(prev_x5), 2),
            "d_pts": int(last - before), "avail": str(p.status) in ("a", "d"),
            "avail_note": avail_note(notes.get(e, [])),
        })
    return out


STATUS = {"a": "Available", "d": "Doubtful", "i": "Injured", "s": "Suspended",
          "u": "Unavailable", "n": "Not eligible"}
GROUPS = {
    "Price and ownership": [("Price", "now_cost", "money"), ("Selected by", "selected_by_percent", "pct"),
                            ("Transfers in (GW)", "transfers_in_event", ""),
                            ("Transfers out (GW)", "transfers_out_event", "")],
    "Season": [("Points", "total_points", ""), ("Points per game", "points_per_game", ""),
               ("Form", "form", ""), ("Minutes", "minutes", ""), ("Starts", "starts", ""),
               ("Goals", "goals_scored", ""), ("Assists", "assists", ""),
               ("xG", "expected_goals", ""), ("xA", "expected_assists", ""),
               ("Clean sheets", "clean_sheets", ""), ("Bonus", "bonus", ""),
               ("Defensive contributions", "defensive_contribution", "")],
    "Per 90": [("xG per 90", "expected_goals_per_90", ""),
               ("xA per 90", "expected_assists_per_90", "")],
    "Set pieces": [("Penalties", "penalties_order", "order"),
                   ("Corners and indirect free kicks", "corners_and_indirect_freekicks_order", "order"),
                   ("Direct free kicks", "direct_freekicks_order", "order")],
    "Status": [("Status", "status", "status"), ("Chance next round", "chance_of_playing_next_round", "pct"),
               ("News", "news", "")],
}


def _fmt(v, kind: str) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)) or v == "":
        return "—"
    if kind == "money":
        return f"£{int(v) / 10:.1f}m"
    if kind == "pct":
        return f"{_num(v):g}%"
    if kind == "status":
        return STATUS.get(str(v), str(v))
    if kind == "order":
        return f"#{int(_num(v))}"
    return str(v)


def player_detail(e: int, players: pd.DataFrame, hist: pd.DataFrame, rows_by_id: dict,
                  grid: dict, teams: pd.DataFrame) -> dict | None:
    pl = players.set_index("id")
    if e not in pl.index or e not in rows_by_id:
        return None
    p = pl.loc[e]
    short = dict(zip(teams["id"].astype(int), teams["short_name"]))
    fields = {g: [(lbl, _fmt(p.get(col), kind)) for lbl, col, kind in items if col in pl.columns]
              for g, items in GROUPS.items()}
    h = hist[hist["element"] == e].copy()
    history = []
    for rnd, g in h.groupby(h["round"].astype(int)):
        history.append({
            "gw": int(rnd),
            "opp": "+".join(short.get(int(o), "?").upper() if hh else short.get(int(o), "?").lower()
                            for o, hh in zip(g["opponent_team"], g["was_home"])),
            "home": bool(g["was_home"].iloc[0]), "mins": int(g["minutes"].sum()),
            "pts": int(g["total_points"].sum()),
            "xg": round(sum(_num(v) for v in g["expected_goals"]), 2),
            "xa": round(sum(_num(v) for v in g["expected_assists"]), 2),
            "xgi": round(sum(_num(v) for v in g["expected_goal_involvements"]), 2),
            "price": int(g["value"].iloc[-1]), "own": int(g["selected"].iloc[-1])})
    history.sort(key=lambda r: r["gw"])
    team = next((t for t in grid.get("teams", []) if t["id"] == int(p["team"])), None)
    return {"row": rows_by_id[e], "fields": fields, "history": history,
            "sparks": {k: [r[k] for r in history] for k in ("pts", "mins", "xgi", "price")},
            "fixtures": team["cells"] if team else []}
