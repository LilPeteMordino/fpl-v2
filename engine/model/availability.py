"""Chance of playing, match by match: FPL's flags, return dates and loan rules, then the
user's overrides. Pure. Live use only: past flags were never archived, so this is a
correction of facts and not something the backtest can measure.

FPL's "chance of playing next round" is about the next gameweek only. Later gameweeks:
  doubt                         available
  "Expected back 20 Dec"        out until that day. For his team's next match FPL's own
                                chance wins: it often still says 0% on the day itself
  "Suspended until 20 Dec"      out until that day, next GW included: a ban's end is fixed
  no date, or left the club     out
"""
from __future__ import annotations

import json
import re
from datetime import date

import pandas as pd

COLS = ["element", "fixture", "factor", "note", "override"]
OUT = {"i", "s", "u", "n"}
MONTHS = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), start=1)}
_DATE = re.compile(r"(?:expected back|until)\s+(\d{1,2})\s+([a-z]{3})[a-z]*", re.I)


def return_date(news, asof: date) -> date | None:
    """The day in 'Expected back 20 Dec' / 'Suspended until 20 Dec'. FPL gives no year: take
    it from the season asof (the snapshot's date) falls in, July to June."""
    m = _DATE.search(news) if isinstance(news, str) else None
    month = MONTHS.get(m.group(2).lower()) if m else None
    if not month:
        return None
    start = asof.year if asof.month >= 7 else asof.year - 1
    try:
        return date(start if month >= 7 else start + 1, month, int(m.group(1)))
    except ValueError:                               # 31 Feb
        return None


def risks(raw) -> list[dict]:
    """FPL's scout_risks as a list of dicts; anything unreadable is an empty list."""
    try:
        rows = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return []
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def loan_gws(scout_risks) -> set[int]:
    """Gameweeks in which a loan player can't face his parent club."""
    return {r["gameweek"] for r in risks(scout_risks)
            if r.get("property") == "loan_ineligible" and isinstance(r.get("gameweek"), int)}


def _matches(sched: pd.DataFrame) -> dict[int, list[tuple]]:
    """{team: [(fixture, gw, day), ...]} in playing order; no kick-off time yet -> the GW's
    first known day."""
    s = sched.assign(day=pd.to_datetime(sched["kickoff_time"], utc=True, errors="coerce"))
    first = s.groupby("gw")["day"].min().sort_index().ffill()
    s["day"] = s["day"].fillna(s["gw"].map(first))
    out: dict[int, list[tuple]] = {}
    for r in s.sort_values(["gw", "day", "fixture"]).itertuples():
        day = None if pd.isna(r.day) else r.day.date()
        for t in (int(r.team_h), int(r.team_a)):
            out.setdefault(t, []).append((int(r.fixture), int(r.gw), day))
    return out


def _fpl_chance(status, chance: float, back: date | None, loans: set, gw: int, day, next_gw: int,
                first: bool) -> tuple[float, str]:
    """first: his team's first match of next_gw, the one FPL's chance is about."""
    if gw in loans:                                  # a double GW: FPL doesn't say which match
        return 0.0, "can't face his parent club"
    if status == "a" and chance >= 1:
        return 1.0, ""
    if status == "n" and next_gw in loans:           # ineligible for that match only
        return 1.0, ""
    is_back = back is not None and day is not None and day >= back
    until = f"out until {back.day} {back:%b}" if back and not is_back else "flagged out"
    if status in OUT:
        ok = is_back and status != "u" and (not first or status == "s")
        return (1.0, "") if ok else (0.0, until)
    if gw == next_gw:
        if chance <= 0:
            return 0.0, until
        return (1.0, "") if chance >= 1 else (chance, f"{chance:.0%} chance of playing")
    return (0.0, until) if back and not is_back else (1.0, "")


def fixture_availability(players: pd.DataFrame, sched: pd.DataFrame, next_gw: int, asof: date,
                         overrides=()) -> pd.DataFrame:
    """One row per (player, fixture) with a chance below 100% or an override.

    next_gw: the gameweek FPL's "next round" meant when the snapshot was taken. After a
    deadline, until new data comes, that is the gameweek just started.
    sched: HistoryView.schedule. overrides: engine.overrides.Override; `plays` replaces
    everything FPL says for those weeks (override=True: factor is then the chance he plays
    outright, see project()), and the later of two entries wins.
    """
    by_team = _matches(sched)
    mine: dict[int, list] = {}
    for o in overrides:
        mine.setdefault(o.element, []).append(o)
    rows = []
    for p in players.to_dict("records"):
        status = p.get("status") or "a"
        c = p.get("chance_of_playing_next_round")
        chance = 1.0 if c is None or pd.isna(c) else float(c) / 100
        loans = loan_gws(p.get("scout_risks"))
        own = mine.get(int(p["id"]), [])
        if status == "a" and chance >= 1 and not loans and not own:
            continue
        back = return_date(p.get("news"), asof)
        seen = False
        for fixture, gw, day in by_team.get(int(p["team"]), []):
            first = gw == next_gw and not seen
            seen = seen or first
            f, note = _fpl_chance(status, chance, back, loans, gw, day, next_gw, first)
            now = [o for o in own if o.gw_from <= gw <= o.gw_to]
            said = next((o for o in reversed(now) if o.plays is not None), None)
            if said:
                f, note = said.plays, f"your override: {said.plays:.0%} to play"
                note += f". {said.note}" if said.note else ""
            elif now and now[-1].note:
                note = "; ".join(x for x in (note, f"your note: {now[-1].note}") if x)
            if f < 1 or note:
                rows.append((int(p["id"]), fixture, f, note, said is not None))
    return pd.DataFrame(rows, columns=COLS)
