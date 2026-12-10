"""Squad state under real FPL rules: purchase prices, sell-on fee, bank, free transfers."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from engine.rules import SeasonRules


class RuleViolation(ValueError):
    pass


def sell_price(purchase: int, now: int) -> int:
    """FPL sell price in 0.1m: you keep half of any rise (rounded down); falls hit in full."""
    if now <= purchase:
        return now
    return purchase + (now - purchase) // 2


@dataclass
class Squad:
    picks: dict[int, int]            # element -> purchase price (0.1m)
    bank: int
    free_transfers: int = 1
    history: list = field(default_factory=list)

    def selling_value(self, prices: dict[int, int]) -> dict[int, int]:
        return {e: sell_price(pp, prices.get(e, pp)) for e, pp in self.picks.items()}

    def budget_available(self, prices: dict[int, int]) -> int:
        return self.bank + sum(self.selling_value(prices).values())


def validate_squad(elements, positions: dict, teams: dict, rules: SeasonRules,
                   previous=None) -> None:
    """previous: the squad before transfers. A club already over the limit because of a
    mid-season move may stay at that count but not grow."""
    elements = list(elements)
    if len(set(elements)) != 15:
        raise RuleViolation(f"squad must have 15 distinct players, got {len(set(elements))}")
    shape = Counter(positions[e] for e in elements)
    if dict(shape) != rules.squad_shape:
        raise RuleViolation(f"squad shape {dict(shape)} != {rules.squad_shape}")
    clubs = Counter(teams[e] for e in elements)
    before = Counter(teams[e] for e in previous) if previous is not None else Counter()
    for club, n in clubs.items():
        if n > max(rules.max_per_club, before.get(club, 0)):
            raise RuleViolation(f"{n} players from club {club}")


def initial_squad(elements, prices: dict, positions: dict, teams: dict,
                  rules: SeasonRules) -> Squad:
    validate_squad(elements, positions, teams, rules)
    cost = sum(prices[e] for e in elements)
    if cost > rules.budget:
        raise RuleViolation(f"squad costs {cost} > budget {rules.budget}")
    return Squad({e: prices[e] for e in elements}, rules.budget - cost, free_transfers=1)


def apply_transfers(squad: Squad, outs, ins, prices: dict, positions: dict, teams: dict,
                    rules: SeasonRules, free_transfer_mode: bool = True) -> tuple[Squad, int]:
    """Make transfers; returns (new squad, hit points to deduct)."""
    outs, ins = list(outs), list(ins)
    if len(outs) != len(ins):
        raise RuleViolation("transfers must be one in for one out")
    if any(o not in squad.picks for o in outs):
        raise RuleViolation("selling a player not in the squad")
    if any(i in squad.picks and i not in outs for i in ins):
        raise RuleViolation("buying a player already in the squad")
    for o, i in zip(sorted(outs, key=lambda e: positions[e]),
                    sorted(ins, key=lambda e: positions[e])):
        if positions[o] != positions[i]:
            raise RuleViolation("transfers must be like-for-like by position")
    sv = squad.selling_value(prices)
    bank = squad.bank + sum(sv[o] for o in outs) - sum(prices[i] for i in ins)
    if bank < 0:
        raise RuleViolation(f"not enough money: bank would be {bank}")
    picks = {e: p for e, p in squad.picks.items() if e not in outs}
    picks.update({i: prices[i] for i in ins})
    validate_squad(picks, positions, teams, rules, previous=squad.picks)
    n = len(ins)
    hits = max(0, n - squad.free_transfers) * rules.hit_cost if free_transfer_mode else 0
    new = Squad(picks, bank, squad.free_transfers, squad.history + [(outs, ins)])
    new.free_transfers = max(squad.free_transfers - n, 0)  # FTs left this GW
    return new, hits


def roll_free_transfers(ft_left: int, rules: SeasonRules, next_gw: int) -> int:
    """FTs available at next_gw's deadline: +1 per GW, capped; season top-ups override."""
    if next_gw in rules.extra_ft_topups:
        return rules.extra_ft_topups[next_gw]
    return min(ft_left + 1, rules.max_free_transfers)


def free_transfers_after_chip(ft_before: int, rules: SeasonRules, next_gw: int) -> int:
    """FTs at next_gw's deadline after a Wildcard/Free Hit week. From 2024-25 the bank is
    kept as it stood before the chip (no +1); before that it reset, giving 1."""
    if next_gw in rules.extra_ft_topups:
        return rules.extra_ft_topups[next_gw]
    return ft_before if rules.chips_keep_fts else 1
