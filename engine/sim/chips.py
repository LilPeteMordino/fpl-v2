"""Chip availability. From 2025-26: two full sets, one per half (GW1-19, GW20-38);
first-half chips expire at the GW19 deadline. Before: one wildcard per half, other chips
once per season. One chip per gameweek. Live windows come from the API `chips` field."""
from __future__ import annotations

from dataclasses import dataclass, field

from engine.rules import SeasonRules

CHIPS = ("wildcard", "freehit", "bboost", "3xc")


class ChipError(ValueError):
    pass


@dataclass
class ChipState:
    rules: SeasonRules
    played: dict = field(default_factory=dict)   # gw -> chip
    allowed: tuple = CHIPS                       # backtest experiments can switch chips off

    def half(self, gw: int) -> int:
        return 1 if gw <= self.rules.first_half_last_gw else 2

    def _used_in(self, chip: str, half: int | None) -> bool:
        return any(c == chip and (half is None or self.half(g) == half)
                   for g, c in self.played.items())

    def can_play(self, chip: str, gw: int) -> bool:
        if chip not in CHIPS or chip not in self.allowed or gw in self.played:
            return False
        per_half = self.rules.two_chip_sets or chip == "wildcard"
        if per_half:
            return not self._used_in(chip, self.half(gw))
        return not self._used_in(chip, None)

    def play(self, chip: str, gw: int) -> None:
        if not self.can_play(chip, gw):
            raise ChipError(f"{chip} not available in GW{gw}")
        self.played[gw] = chip

    def expiry(self, chip: str, gw: int, last_gw: int = 38) -> int:
        """Last GW this chip can still be played if kept from gw."""
        per_half = self.rules.two_chip_sets or chip == "wildcard"
        if per_half and self.half(gw) == 1:
            return min(self.rules.first_half_last_gw, last_gw)
        return last_gw

    def available(self, gw: int) -> list[str]:
        return [c for c in CHIPS if self.can_play(c, gw)]
