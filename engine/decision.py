"""The Decision Screen's payload: a JSON-ready dict built from a LiveRecommendation.

Pure: no I/O. jobs/decide.py writes it after every snapshot; app/ draws it.
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Mapping

import pandas as pd

from engine.model.availability import loan_gws, risks
from engine.model.project import PARTS
from engine.rules import rules_for
from engine.sim.squad import roll_free_transfers

SCHEMA_VERSION = 2
POS = {1: "GK", 2: "DEF", 3: "MID", 4: "FWD"}
POS_ORDER = ["GK", "DEF", "MID", "FWD"]
PART_LABELS = {"pts_app": "appearance", "pts_att": "goals and assists",
               "pts_cs": "clean sheet", "pts_gc": "goals conceded", "pts_saves": "saves",
               "pts_bonus": "bonus", "pts_cards": "cards",
               "pts_dc": "defensive contributions"}
CHIP_NAMES = {"wildcard": "Wildcard", "freehit": "Free Hit", "bboost": "Bench Boost",
              "3xc": "Triple Captain"}
TIE = 0.1
ROTATION_MIN = 60


def fixture_text(team: int, gw: int, fixtures: pd.DataFrame, short: dict) -> str:
    """'CHE (H)', 'ars (A)', 'BLANK', or a double joined with ' + '."""
    f = fixtures[fixtures["event"] == gw]
    f = f.sort_values("kickoff_time") if "kickoff_time" in f else f
    out = []
    for r in f.itertuples():
        if int(r.team_h) == team:
            out.append(f"{short.get(int(r.team_a), '?').upper()} (H)")
        elif int(r.team_a) == team:
            out.append(f"{short.get(int(r.team_h), '?').lower()} (A)")
    return " + ".join(out) or "BLANK"


def pair_transfers(outs: list, ins: list, element_type: Mapping) -> list[tuple]:
    """Pair each sale with a purchase of the same position (in the engine's order)."""
    left, pairs = list(ins), []
    for o in outs:
        i = next((i for i in left if element_type[i] == element_type[o]), left[0])
        left.remove(i)
        pairs.append((o, i))
    return pairs


def player_why(row: Mapping) -> str:
    """Flags, expected minutes, then the three biggest points sources."""
    bits = []
    n_fix, avail = int(row.get("n_fix", 1)), float(row.get("avail", 1.0))
    if n_fix == 0:
        bits.append("blank GW")
    elif n_fix > 1:
        bits.append(f"{n_fix} fixtures")
    note = row.get("avail_note") or ""
    if note:
        bits.append(note)
    elif avail == 0:
        bits.append("flagged out")
    elif avail < 1:
        bits.append(f"{avail:.0%} chance of playing")
    bits.append(f"xMins {float(row.get('xmins', 0)):.0f}")
    top = sorted(((abs(float(row.get(k, 0.0))), k) for k in PARTS), reverse=True)[:3]
    bits += [f"{PART_LABELS[k]} {float(row[k]):.1f}" for v, k in top if v >= 0.05]
    return " · ".join(bits)


def _names(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _likelihood(raw) -> int:
    try:
        rows = json.loads(raw) if isinstance(raw, str) else (raw or [])
        return int(next((r.get("likelihood", 0) for r in rows if r.get("offset") == 0), 0))
    except (ValueError, TypeError, AttributeError):
        return 0


def _price(level: str, text: str) -> dict:
    """FPL's own price forecast; it has no history to check it against."""
    return {"level": level, "tag": "unvalidated", "text": text}


def _override_text(o, later: bool = False) -> str:
    weeks = f"GW{o.gw_from}" if o.gw_from == o.gw_to else f"GW{o.gw_from}–{o.gw_to}"
    if o.plays is None:
        return f"{'your' if later else 'Your'} note on {o.name} ({weeks}): {o.note}"
    return f"{'' if later else 'Your override: '}{o.name} {o.plays:.0%} to play in {weeks}. {o.note}".strip()


def build_alerts(squad: list, xi: list, players: pd.DataFrame, proj_gw: pd.DataFrame, *,
                 ins=(), outs=(), gw: int | None = None, last_gw: int | None = None,
                 overrides=(), problems=()) -> list:
    """squad: after the advised moves. gw, last_gw: the gameweek advised on and the end of the
    look-ahead. Order: your overrides file, this week's team news, risks, prices."""
    pl = players.drop_duplicates("id").set_index("id")
    xmins = proj_gw.set_index("element")["xmins"]
    top = [{"level": "warn", "text": f"Overrides file: {p}"} for p in problems]
    later = [o for o in overrides if last_gw is not None and o.gw_from > last_gw]
    top += [{"level": "info", "text": _override_text(o)} for o in overrides if o not in later]
    top += [{"level": "info", "text": "Saved for later: " + _override_text(o, later=True)}
            for o in later]
    told = {o.element: o.plays for o in overrides
            if o.plays is not None and gw is not None and o.gw_from <= gw <= o.gw_to}
    news, risk, yellow, fall_fast, fall, rise, hurry = [], [], [], [], [], [], []
    for e in squad:
        if e not in pl.index:
            continue
        p = pl.loc[e]
        name = p["web_name"]
        cop = p.get("chance_of_playing_next_round")
        on_loan = gw is not None and gw in loan_gws(p.get("scout_risks"))
        if p.get("status", "a") != "a" or (pd.notna(cop) and cop < 100):
            said = (p.get("news") or "").strip() or f"flagged ({p.get('status')})"
            news.append({"level": "warn", "text": f"{name}: {said}"})
        elif (e in xi and e in xmins.index and xmins[e] < ROTATION_MIN and not on_loan
              and e not in told):
            news.append({"level": "warn",
                         "text": f"{name}: rotation risk, about {xmins[e]:.0f} expected minutes"})
        if on_loan and e not in told:
            risk.append({"level": "warn",
                         "text": f"{name} can't play in GW{gw}: he can't face his parent club."})
        if any(r.get("property") == "suspension_risk" for r in risks(p.get("scout_risks"))):
            yellow.append(name)
        lk = _likelihood(p.get("price_change_projections"))
        if e in ins:
            if lk >= 2:
                hurry.append(_price("warn", f"Buying {name}? Likely to rise in price soon."))
        else:
            (fall_fast if lk <= -4 else fall if lk <= -2 else rise if lk >= 2 else []).append(name)
    for e in outs:
        if e in pl.index and _likelihood(pl.loc[e].get("price_change_projections")) <= -2:
            hurry.append(_price("warn", f"Selling {pl.loc[e]['web_name']}? "
                                        "Likely to fall in price soon."))
    if not news and all(told.get(e, 1) >= 1 for e in squad):
        news.append({"level": "ok", "text": "No injuries or doubts in your squad."})
    if yellow:
        risk.append({"level": "warn", "text": f"{_names(yellow)} {'is' if len(yellow) == 1 else 'are'}"
                                              " one yellow card from a ban."})
    if fall_fast:
        hurry.append(_price("warn", f"{_names(fall_fast)} very likely to fall in price soon."))
    if fall:
        hurry.append(_price("warn", f"{_names(fall)} likely to fall in price."))
    if rise:
        hurry.append(_price("info", f"{_names(rise)} likely to rise in price."))
    return top + news + risk + hurry


def chip_tile(flag, my_chips: pd.DataFrame, chips: pd.DataFrame, gw: int) -> dict:
    """The Decision Screen's chip tile. flag: engine.chips.planner.ChipFlag, or None when it
    could not be worked out (the tile then falls back to the Step 3 text)."""
    from engine.chips.windows import ApiChips, windows
    api = ApiChips(windows(chips, my_chips))
    best = []
    if flag is not None:
        for c in ("freehit", "bboost", "3xc"):
            if c in flag.best:
                g, v = flag.best[c]
                best.append({"chip": c, "name": CHIP_NAMES[c], "gw": int(g),
                             "value": round(float(v), 1)})
    if flag is not None and flag.chip:
        return {"state": "play", "best": best, "chip": flag.chip,
                "text": f"Play {CHIP_NAMES[flag.chip]} this week: {flag.gain:+.1f} pts projected. "
                        "Best week left for it."}
    left = api.available(gw)
    if left:
        text = ("None advised this week." if flag is not None else
                f"None advised this week. Left: {', '.join(sorted(CHIP_NAMES[c] for c in left))}.")
        return {"state": "not_advised", "text": text, "best": best}
    nxt = chips[chips["start_event"] > gw]["start_event"]
    when = f"the next set opens in GW{int(nxt.min())}" if len(nxt) else "no more this season"
    opened = any(w.start <= gw <= w.stop for w in api.wins)
    why = "All chips for this half are used" if opened else "No chips are open"
    return {"state": "none_left", "best": best, "text": f"None this week. {why}; {when}."}


def build_decision(rec, players: pd.DataFrame, teams: pd.DataFrame, fixtures: pd.DataFrame,
                   my_chips: pd.DataFrame, chips: pd.DataFrame, *, season: str,
                   snapshot_ts: str, snapshot_kind: str, deadline: str, model_version: str,
                   now: datetime, rank: dict | None = None,
                   chip_flag=None, overrides_hash: str = "none") -> dict:
    """rank: engine.rank.layer.rank_context output, or None (no ownership sample yet)."""
    gw = rec.gw
    short = dict(zip(teams["id"].astype(int), teams["short_name"]))
    pl = players.set_index("id")
    proj = rec.projections
    gws = sorted(proj["gw"].unique())
    now_rows = proj[proj["gw"] == gw].drop_duplicates("element").set_index("element")
    by_gw = proj.pivot_table(index="element", columns="gw", values="xpts")

    eo = (rank or {}).get("eo") or {}
    rcap = (rank or {}).get("captain")
    xnow = now_rows["xpts"].astype(float)
    cap_id, vice_id = rec.captain, rec.vice
    if rcap:
        cap_id = rcap[rcap["recommended"]]["id"]
        vice_id = max((e for e in rec.xi if e != cap_id), key=lambda e: (xnow.get(e, 0.0), -e))

    def entry(e, role=""):
        p, r = pl.loc[e], now_rows.loc[e] if e in now_rows.index else {}
        o = eo.get(int(e)) or eo.get(str(int(e))) or {}
        return {"eo_near": o.get("near"), "eo_top": o.get("top"),"id": int(e), "name": str(p["web_name"]), "pos": POS[int(p["element_type"])],
                "team": short.get(int(p["team"]), "?"),
                "fixture": fixture_text(int(p["team"]), gw, fixtures, short),
                "price": int(p["now_cost"]), "xpts": round(float(r.get("xpts", 0.0)), 2),
                "xmins": round(float(r.get("xmins", 0.0)), 1), "new": e in rec.ins,
                "role": role, "why": player_why(r) if len(r) else ""}

    def role(e):
        return "C" if e == cap_id else "VC" if e == vice_id else ""

    xi = sorted((entry(e, role(e)) for e in rec.xi),
                key=lambda x: (POS_ORDER.index(x["pos"]), -x["xpts"]))
    bench = [entry(e, role(e)) for e in rec.bench]
    bench.sort(key=lambda x: x["pos"] != "GK")      # GK first, outfield order kept

    pairs = pair_transfers(rec.outs, rec.ins, pl["element_type"])

    def series(e):
        return [round(float(by_gw.loc[e, g]) if e in by_gw.index else 0.0, 2) for g in gws]

    transfers = []
    flow = {o: int(pl.loc[o, "now_cost"]) - int(pl.loc[i, "now_cost"]) for o, i in pairs}
    for o, i in pairs:
        so, si = series(o), series(i)
        out_e, in_e = entry(o), entry(i)
        out_e.update(xpts_by_gw=so, total=round(sum(so), 1))
        in_e.update(xpts_by_gw=si, total=round(sum(si), 1))
        diffs = " ".join(f"{b - a:+.1f}" for a, b in zip(so, si))
        why = (f"{in_e['name']} {sum(si):.1f} vs {out_e['name']} {sum(so):.1f} over "
               f"GW{gws[0]}–{gws[-1]} (per GW: {diffs}).")
        others = rec.bank + sum(v for k, v in flow.items() if k != o)
        if len(pairs) > 1 and others < 0:
            why += " This sale pays for the other move."
        transfers.append({"out": out_e, "in": in_e, "gain": round(sum(si) - sum(so), 1),
                          "why": why})

    transfers.sort(key=lambda t: -t["gain"])
    rules = rules_for(season)
    n = len(pairs)
    ft_after = roll_free_transfers(max(rec.free_transfers - n, 0), rules, gw + 1)
    bank_after = int(rec.bank + sum(flow.values()))
    cap, vice = entry(cap_id, "C"), entry(vice_id, "VC")
    top3 = sorted(xi, key=lambda x: -x["xpts"])[:3]
    cap["why"] = ("Top projections in your XI: "
                  + ", ".join(f"{x['name']} {x['xpts']:.1f}" for x in top3) + ".")
    if rcap:
        def pick(b):
            if b is None:
                return None
            e = entry(b["id"])
            return {**b, "name": e["name"], "team": e["team"], "fixture": e["fixture"]}
        cap.update(protect=pick(rcap["protect"]), chase=pick(rcap["chase"]),
                   recommended=rcap["recommended"])
    diffs = []
    for d in (rank or {}).get("differentials") or []:
        diffs.append({**d, "team": short.get(int(d["team"]), "?"),
                      "fixture": fixture_text(int(d["team"]), gw, fixtures, short)})
    projected = sum(x["xpts"] for x in xi) + cap["xpts"]
    made = list(getattr(rec, "made", []) or [])
    made_hits = int(getattr(rec, "made_hits", 0) or 0)
    m = len(made)
    if m:
        headline = (f"You've made {m} transfer{'s' if m != 1 else ''}. "
                    + (f"Make {n} more. " if n else "Make no more. ") + f"Captain {cap['name']}.")
    else:
        headline = (f"Make {n} transfer{'s' if n != 1 else ''}. Captain {cap['name']}." if n
                    else f"No transfers. Captain {cap['name']}.")

    ties = []
    by_pos = {}
    for x in xi:
        by_pos.setdefault(x["pos"], []).append(x)
    gk_b = next((b for b in bench if b["pos"] == "GK"), None)
    if gk_b and by_pos.get("GK") and abs(by_pos["GK"][0]["xpts"] - gk_b["xpts"]) <= TIE:
        ties.append(f"{by_pos['GK'][0]['name']} / {gk_b['name']}")
    outfield_xi = [x for x in xi if x["pos"] != "GK"]
    weakest = min(outfield_xi, key=lambda x: x["xpts"]) if outfield_xi else None
    ob = [b for b in bench if b["pos"] != "GK"]
    if weakest and ob and abs(weakest["xpts"] - ob[0]["xpts"]) <= TIE:
        ties.append(f"{weakest['name']} / {ob[0]['name']}")
    for a, b in zip(ob, ob[1:]):
        if abs(a["xpts"] - b["xpts"]) <= TIE:
            ties.append(f"{a['name']} / {b['name']}")

    return {
        "schema": SCHEMA_VERSION,
        "meta": {"season": season, "gw": int(gw), "deadline": deadline,
                 "snapshot_ts": snapshot_ts, "snapshot_kind": snapshot_kind,
                 "model_version": model_version, "created_at": now.isoformat(timespec="seconds"),
                 "horizon": [int(gws[0]), int(gws[-1])], "overrides": overrides_hash},
        "summary": {"n_transfers": n, "hits": int(rec.hits), "gain": round(float(rec.gain), 1),
                    "gain_points": round(sum(t["gain"] for t in transfers) - 4 * rec.hits, 1),
                    "ft_before": int(rec.free_transfers), "ft_after": int(ft_after),
                    "bank_after": bank_after, "projected_points": round(projected, 1),
                    "headline": headline, "made": m, "made_hits": made_hits},
        "transfers": transfers,
        "made": [{"out": entry(o), "in": entry(i)} for o, i in made],
        "captain": cap,
        "vice": vice,
        "xi": xi,
        "bench": bench,
        "near_ties": ties,
        "chip": chip_tile(chip_flag, my_chips, chips, gw),
        "alerts": build_alerts(list(rec.squad), list(rec.xi), players,
                               proj[proj["gw"] == gw], ins=rec.ins, outs=rec.outs, gw=int(gw),
                               last_gw=int(gws[-1]), overrides=rec.overrides,
                               problems=rec.override_problems),
        "notes": list(rec.notes),
        "ownership": (rank or {}).get("sample"),
        "differentials": diffs,
    }
