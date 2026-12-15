"""Transfers already made for the next deadline (from overrides.toml), applied to the squad,
bank and free transfers before the advice is worked out. Each is checked like a real
transfer; one that fails is skipped with a reason and the next still applies. The bank is
checked once, after all of them, as FPL does."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import pandas as pd

# The bank is last gameweek's and moves are priced today, so a player bought earlier in the
# week may have risen since. An overspend up to this much per move (0.3m) is price drift:
# the move stays and the bank is shown as zero.
DRIFT_PER_MOVE = 3


@dataclass
class Made:
    squad: list[int]
    bank: int
    ft: int
    hits: int
    moves: list[tuple[int, int]]
    problems: list[str]


def apply_made(squad: list[int], bank: int, ft: int, entries: list, players: pd.DataFrame,
               rules) -> Made:
    """entries: engine.overrides.MadeEntry in file order. Prices are current prices (sale
    prices are approximated the same way everywhere else). Never raises: on unexpected data
    the moves are ignored and the reason given."""
    try:
        return _apply(list(squad), bank, ft, entries, players, rules)
    except Exception as exc:  # noqa: BLE001 - a scheduled run must never stop here
        return Made(list(squad), bank, ft, 0, [], [
            f"transfers already made were ignored: unexpected data ({type(exc).__name__})."])


def _apply(squad: list[int], bank: int, ft: int, entries: list, players: pd.DataFrame,
           rules) -> Made:
    pl = players.set_index("id")
    squad = list(squad)
    moves: list[tuple[int, int]] = []
    problems: list[str] = []
    for e in entries:
        label = f"transfer {e.out_name} → {e.in_name} skipped"
        owned = [o for o in e.out_ids if o in squad]
        if not owned:
            problems.append(f"{label}: {e.out_name} isn't in your squad.")
            continue
        o, i = owned[0], e.in_id
        if i in squad:
            problems.append(f"{label}: {e.in_name} is already in your squad.")
            continue
        if o not in pl.index or i not in pl.index:
            problems.append(f"{label}: one of them isn't in FPL's player list.")
            continue
        if int(pl.loc[o, "element_type"]) != int(pl.loc[i, "element_type"]):
            problems.append(f"{label}: they play in different positions.")
            continue
        club = int(pl.loc[i, "team"])
        after = [i if e2 == o else e2 for e2 in squad]
        if Counter(int(pl.loc[x, "team"]) for x in after if x in pl.index)[club] > rules.max_per_club:
            problems.append(f"{label}: you'd have more than {rules.max_per_club} players "
                            "from one club.")
            continue
        squad = after
        bank += int(pl.loc[o, "now_cost"]) - int(pl.loc[i, "now_cost"])
        moves.append((o, i))
    # FPL checks the bank once for moves confirmed together, so a later sale can pay for an
    # earlier buy. If the total overspends, the last moves are the ones dropped.
    while bank < -DRIFT_PER_MOVE * len(moves) and moves:
        o, i = moves.pop()
        squad = [o if x == i else x for x in squad]
        bank -= int(pl.loc[o, "now_cost"]) - int(pl.loc[i, "now_cost"])
        problems.append(f"transfer {pl.loc[o, 'web_name']} → {pl.loc[i, 'web_name']} skipped: "
                        "your bank would go below zero at today's prices.")
    if bank < 0:
        problems.append(f"your bank comes to −£{-bank / 10:.1f}m at today's prices, most likely "
                        "a price rise since your moves, so it is counted as £0.0m.")
        bank = 0
    n = len(moves)
    return Made(squad, bank, max(ft - n, 0), max(n - ft, 0), moves, problems)
