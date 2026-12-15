"""Track Record (Step 6): every line over the same gameweeks, replayed weeks marked. Pure."""
from __future__ import annotations

import json
import math

import pandas as pd

LINES = [("you", "You"), ("model", "Model's own team"), ("advice", "Advice on your squad"),
         ("B1_do_nothing", "Do nothing"), ("B2_ppg_x_starts", "PPG baseline"),
         ("B3_last3_chaser", "Last-3 chaser"), ("avg", "Overall average")]
MODEL_KEY = "live_chips"


def advice_points(log: pd.DataFrame, hit_cost: int = 4) -> dict[int, float]:
    """Points the logged advice scored, per finished GW: its XI plus the captain again
    (twice more on Triple Captain, plus the bench on Bench Boost), minus hits (including
    hits already taken on transfers listed as made). A Free Hit or
    wildcard week is scored on the logged squad: its one-week team isn't logged. No autosubs. The last run before each
    deadline counts."""
    out: dict[int, float] = {}
    if not len(log):
        return out
    for gw, g in log.groupby("gw"):
        g = g[g["created_at"] == g["created_at"].max()]
        squad = g[g["record_type"] == "squad"]
        if not len(squad) or g["scored_at"].isna().any():
            continue
        payload = json.loads(squad["payload_json"].iloc[0])
        pts = g[g["record_type"] == "player"].set_index("element_id")["actual_points"]
        names = payload["xi"] + (payload.get("bench", []) if payload.get("chip") == "bboost"
                                 else [])
        score = sum(_num(pts.get(e)) for e in names)
        cap = g[g["record_type"] == "captain"]["actual_points"]
        times = 2 if payload.get("chip") == "3xc" else 1
        score += times * (_num(cap.iloc[0]) if len(cap) else 0.0)
        # every transfer row repeats the GW's total hits
        hits = [json.loads(p).get("hits", 0) for p in
                g[g["record_type"] == "transfer"]["payload_json"].dropna()]
        made_hits = int(payload.get("made_hits") or 0)
        out[int(gw)] = score - hit_cost * (max(hits, default=0) + made_hits)
    return out


def _num(v) -> float:
    return 0.0 if v is None or pd.isna(v) else float(v)


def _clean(v):
    if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NA:
        return None
    f = float(v)
    return int(f) if f.is_integer() else round(f, 2)


def _total(points: list) -> float | None:
    have = [p for p in points if p is not None]
    return _clean(sum(have)) if have else None


def build_track(replays: pd.DataFrame, you: pd.DataFrame, avg: dict[int, float],
                advice: dict[int, float], live_from: int | None, accuracy_live: dict[int, dict],
                captain_hits: dict[int, float], meta: dict) -> dict:
    # a week counts once every full-season line has it, so all totals cover the same weeks
    last = int(min(replays["gw"].max(), you["gw"].max(), max(avg, default=0)))
    if last < 1:
        raise ValueError("no final gameweek yet")
    gws = list(range(1, last + 1))
    replay_gws = [g for g in gws if live_from is None or g < live_from]
    by = {s: d.set_index("gw")["points"].to_dict() for s, d in replays.groupby("strategy")}
    ver = meta.get("model_version", "?")
    data = {"you": (you.set_index("gw")["points"].to_dict(), "Your FPL entry history, hits taken off"),
            "model": (by.get(MODEL_KEY, {}), f"Frozen model with the live chip rule, picking from "
                                             f"GW1 under real rules (model {ver})"),
            "advice": (advice, "Logged before each deadline: the advised XI with its captain, hits "
                               "taken off, no autosubs"),
            "B1_do_nothing": (by.get("B1_do_nothing", {}), "The model's GW1 squad, never changed"),
            "B2_ppg_x_starts": (by.get("B2_ppg_x_starts", {}),
                                "Points per game x start rate, one free transfer a week"),
            "B3_last3_chaser": (by.get("B3_last3_chaser", {}),
                                "Points over the last 3 GWs, one free transfer a week"),
            "avg": (avg, "FPL's average score per gameweek")}
    lines = []
    for key, name in LINES:
        src, source = data[key]
        pts = [_clean(src.get(g)) for g in gws]
        lines.append({"key": key, "name": name, "source": source, "points": pts,
                      "total": _total(pts)})
    adv = next(x for x in lines if x["key"] == "advice")
    mine = next(x for x in lines if x["key"] == "you")["points"]
    adv["you_same_weeks"] = _total([m for m, a in zip(mine, adv["points"]) if a is not None])

    by_gw = []
    for i, g in enumerate(gws):
        row = {"gw": g, "replay": g in replay_gws}
        row.update({x["key"]: x["points"][i] for x in lines})
        row["gap"] = (None if row["you"] is None or row["model"] is None
                      else _clean(row["you"] - row["model"]))
        by_gw.append(row)

    model = replays[replays["strategy"] == MODEL_KEY].set_index("gw")
    accuracy = []
    for g in gws:
        if g in replay_gws:
            accuracy.append({"gw": g, "spearman": _clean(model.at[g, "spearman"]),
                             "p20": _clean(model.at[g, "p_at_20"]), "captain_hit": None,
                             "kind": "replay"})
        elif g in accuracy_live:
            a = accuracy_live[g]
            accuracy.append({"gw": g, "spearman": _clean(a.get("spearman")),
                             "p20": _clean(a.get("p20")), "captain_hit": _clean(captain_hits.get(g)),
                             "kind": "live"})

    chips = []
    yp = you.set_index("gw")
    for g in gws:
        if g in yp.index and isinstance(yp.at[g, "chip"], str):
            chips.append({"who": "You", "chip": yp.at[g, "chip"], "gw": g, "projected": None,
                          "actual": None, "gw_points": _clean(yp.at[g, "points"])})
        if g in model.index and isinstance(model.at[g, "chip"], str):
            chips.append({"who": "Model", "chip": model.at[g, "chip"], "gw": g,
                          "projected": _clean(model.at[g, "chip_gain_proj"]),
                          "actual": _clean(model.at[g, "chip_points"]),
                          "gw_points": _clean(model.at[g, "points"])})
    return {"schema": 1, "meta": meta, "gws": gws, "replay_gws": replay_gws, "lines": lines,
            "advice_from": next((g for g in gws if advice.get(g) is not None), None),
            "rank": [_clean(yp.at[g, "overall_rank"]) if g in yp.index else None for g in gws],
            "by_gw": by_gw, "accuracy": accuracy, "chips": chips}
