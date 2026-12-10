"""v1's chip rules (FPL repo, src/backtest.py, commit 3cde236), ported to run inside v2's
simulator so both chip logics face identical rules: sell-on fee, real chip allowance per
season, hits, FT banking, autosubs and the same projections.

v1 rules, in v1's order (one chip per GW):
  Wildcard   1st half: GW6-8 if >=3 squad players project under 60 minutes.
             2nd half: 2 GWs (else 1) before the Bench Boost 2 target.
  Free Hit   the half's biggest blank GW (most teams with no fixture), if a squad
             player blanks then.
  Triple C.  1st half: if a double exists in the half, the first GW the captain's club
             doubles; otherwise a premium (>=10.0m) captain at home to a weak side.
             2nd half: the best premium squad player in a double GW (projected points).
  Bench B.   1st half: GW1 if all 15 project >=75 minutes, else the GW after Wildcard 1.
             2nd half: the biggest double GW (most teams doubling) in GW28-38.
  Older seasons (one set of chips): v1's "classic" mode, i.e. TC/BB/FH only by the
  2nd-half rules, wildcard each half.

Translation choices (v2 has no FPL difficulty ratings): "weak side" = one of the 6 weakest
teams by the model's xG strength. Targets are re-derived each week from the fixtures visible
then, so with limited sight a double appears only `sight` GWs ahead; v1 scanned the final
fixture list once (sight=None reproduces that).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from engine.sim.chips import ChipState

TC_PREMIUM = 100
WC1_WINDOW = (6, 8)
WC1_RISK_COUNT = 3
WC1_MIN_FLOOR = 60.0
BB1_GW1_FLOOR = 75.0
BB2_WINDOW = (28, 38)
WC2_LEAD = (2, 1)
SET2_START = 20


def visible_counts(counts: dict, gw: int, sight: int | None) -> dict:
    """counts: gw -> {team: fixtures}. Beyond the sight every team looks like it plays once."""
    if sight is None:
        return counts
    return {g: (c if g <= gw + sight else {t: 1 for t in c}) for g, c in counts.items()}


def _blanks(c: dict) -> int:
    return sum(1 for n in c.values() if n == 0)


def _doubles(c: dict) -> int:
    return sum(1 for n in c.values() if n >= 2)


def _argmax(counts: dict, lo: int, hi: int, f) -> int | None:
    best, best_n = None, 0
    for g in range(lo, hi + 1):
        if g in counts and f(counts[g]) > best_n:
            best, best_n = g, f(counts[g])
    return best


@dataclass
class V1ChipRule:
    sight: int | None = 4
    wc1_gw: int | None = None
    log: list = field(default_factory=list)

    def decide(self, gw: int, chips: ChipState, counts_all: dict, before: list, after: list,
               teams: dict, prices: dict, xmins: dict, captain: int, home: dict,
               opponent: dict, weak: set, X_long) -> str | None:
        """before/after: squad before/after this week's normal transfers. home/opponent:
        team -> bool / opposing team this GW (single fixture). X_long: element x gw xPts."""
        counts = visible_counts(counts_all, gw, self.sight)
        two = chips.rules.two_chip_sets
        half = 1 if gw <= chips.rules.first_half_last_gw else 2
        end = chips.rules.first_half_last_gw if half == 1 else 38
        start = 2 if half == 1 else SET2_START
        can = lambda c: chips.can_play(c, gw) and (two or c == "wildcard" or half == 2)
        say = lambda c, why: (self.log.append((gw, c, why)), c)[1]
        n_now = counts.get(gw, {})

        if gw == 1:
            if can("bboost") and all(xmins.get(e, 0) >= BB1_GW1_FLOOR for e in after):
                return say("bboost", "GW1: all 15 project a secure starting place")
            return None

        bb2 = _argmax(counts, max(BB2_WINDOW[0], gw), BB2_WINDOW[1], _doubles) \
            if half == 2 else None
        # wildcard
        if can("wildcard"):
            if half == 1 and WC1_WINDOW[0] <= gw <= WC1_WINDOW[1]:
                risk = sum(1 for e in before if xmins.get(e, 0) < WC1_MIN_FLOOR)
                if risk >= WC1_RISK_COUNT:
                    self.wc1_gw = gw
                    return say("wildcard", f"{risk} squad players under 60 projected minutes")
            if half == 2 and bb2 is not None:
                wc2 = next((bb2 - k for k in WC2_LEAD if SET2_START <= bb2 - k < bb2), None)
                if wc2 == gw:
                    return say("wildcard", f"building for the GW{bb2} Bench Boost")
        # free hit
        if can("freehit"):
            target = _argmax(counts, max(start, gw), end, _blanks)
            if target == gw and any(n_now.get(teams[e], 1) == 0 for e in before):
                return say("freehit", f"biggest blank GW in view ({_blanks(n_now)} teams out)")
        # triple captain
        if can("3xc"):
            if half == 1:
                has_dgw = any(_doubles(counts[g]) for g in range(max(start, gw), end + 1)
                              if g in counts)
                cteam = teams[captain]
                if has_dgw:
                    if n_now.get(cteam, 1) >= 2:
                        return say("3xc", "captain's club doubles")
                elif (prices.get(captain, 0) >= TC_PREMIUM and home.get(cteam)
                      and opponent.get(cteam) in weak):
                    return say("3xc", "premium captain at home to a weak side")
            else:
                best = None
                for g in range(max(gw, SET2_START), 39):
                    if g not in counts or not _doubles(counts[g]) or g not in X_long.columns:
                        continue
                    for e in after:
                        if counts[g].get(teams[e], 1) < 2:
                            continue
                        xp = float(X_long[g].get(e, 0.0))
                        score = xp + (1000 if prices.get(e, 0) >= TC_PREMIUM else 0)
                        if best is None or score > best[0]:
                            best = (score, g, e)
                if best and best[1] == gw:   # v1: the armband goes to the week's captain
                    return say("3xc", "best premium player in a double GW")
        # bench boost
        if can("bboost"):
            if half == 1 and self.wc1_gw is not None and gw == self.wc1_gw + 1:
                return say("bboost", "the GW after the Wildcard")
            if half == 2 and bb2 == gw:
                return say("bboost", f"biggest double GW in view ({_doubles(n_now)} teams)")
        return None
