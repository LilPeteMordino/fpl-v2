"""Transfers already made for the next deadline (from overrides.toml), applied to the squad,
bank and free transfers before the advice is worked out. Each is checked like a real
transfer; one that fails is skipped with a reason and the next still applies."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import pandas as pd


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
    prices are approximated the same way everywhere else)."""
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
        new_bank = bank + int(pl.loc[o, "now_cost"]) - int(pl.loc[i, "now_cost"])
        if new_bank < 0:
            problems.append(f"{label}: your bank would go below zero at today's prices.")
            continue
        squad, bank = after, new_bank
        moves.append((o, i))
    n = len(moves)
    return Made(squad, bank, max(ft - n, 0), max(n - ft, 0), moves, problems)
