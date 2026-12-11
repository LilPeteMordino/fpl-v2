"""Chip windows from the API `chips` table and chips played from `my_chips`.

Nothing here knows how many chip sets a season has or where they split: each API row is one
window (chip, start_event, stop_event), and a chip is used in a window when `my_chips` has
it in that range. `ApiChips` answers the questions `engine.opt.chips.decide` asks of a
`ChipState` (available, expiry), so the live flag and the backtest share one rule.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from engine.sim.chips import CHIPS


def _order(chip: str) -> int:
    return CHIPS.index(chip) if chip in CHIPS else len(CHIPS)


@dataclass(frozen=True)
class Window:
    chip: str
    start: int
    stop: int
    used_gw: int | None


def windows(chips: pd.DataFrame, my_chips: pd.DataFrame) -> list[Window]:
    used = list(zip(my_chips.get("name", []), my_chips.get("event", [])))
    out = []
    for r in chips.itertuples():
        s, e = int(r.start_event), int(r.stop_event)
        gw = next((int(g) for n, g in used if n == r.name and pd.notna(g) and s <= g <= e), None)
        out.append(Window(str(r.name), s, e, gw))
    return sorted(out, key=lambda w: (w.start, _order(w.chip), w.stop))


@dataclass
class ApiChips:
    wins: list
    played: dict = field(default_factory=dict)      # gw -> chip (what-if / simulation)

    def _unused(self) -> list[Window]:
        return [w for w in self.wins if w.used_gw is None and not any(
            c == w.chip and w.start <= g <= w.stop for g, c in self.played.items())]

    def held(self, gw: int) -> list[Window]:
        return [w for w in self._unused() if w.stop >= gw]

    def available(self, gw: int) -> list[str]:
        if gw in self.played:
            return []
        ok = {w.chip for w in self._unused() if w.start <= gw <= w.stop}
        return sorted(ok, key=_order)

    def expiry(self, chip: str, gw: int, last_gw: int = 38) -> int:
        ws = [w for w in self._unused() if w.chip == chip and w.stop >= gw]
        inside = [w for w in ws if w.start <= gw]
        w = (inside or sorted(ws, key=lambda w: w.start) or [None])[0]
        return min(w.stop, last_gw) if w else gw - 1
