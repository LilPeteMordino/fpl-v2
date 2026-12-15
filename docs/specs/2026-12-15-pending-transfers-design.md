# Transfers already made (short design)

Status: approach chosen by the user, 15 Dec 2026 (list each transfer). Awaiting approval.

## Why
FPL's public data shows your new squad only after the deadline. Until then the advice starts
from last week's team, bank and free transfers. In GW15 it still said "make 2 transfers" on
11 and 12 Dec, after you had made them on 10 Dec. Harmless that week because your moves
matched the advice; wrong in any week they don't.

## Approaches
| Option | Trade-off |
|---|---|
| **List each transfer in `overrides.toml` (chosen)** | Two short lines per move. A forgotten move leaves the advice as wrong as today |
| List the whole squad | Harder to get wrong with many moves, but 15 names and a bank to type on a phone |
| Read the team with your FPL login | Exact, but your login is stored on GitHub, and it breaks when FPL changes its sign-in |

## What you type
```toml
[[transfer]]
gw = 16
out = "Gomez"
in = "Gibbs-White"
```
`in_team = "NFO"` is needed only when two players share the name. `out` is matched among
your squad, so it rarely needs a team. As with player entries: accents and capitals don't
matter, curly quotes are fixed, and a pushed change reworks the pages a few minutes later.

## What the app does
1. **Only for the next deadline.** An entry for an earlier gameweek is ignored silently
   (FPL's own data shows that team by then). An entry for a later one is ignored with a note.
2. **In the order listed**, so a chain (buy A, later swap A for B) works.
3. **Checked like a real transfer:** `out` must be in your squad, `in` must not; same
   position; at most 3 per club; the bank, checked after all the moves as FPL does, can't
   go below zero (if it would, the last moves are dropped). A failing entry is skipped,
   the Decision page says why, and the next entries still apply.
4. **Money and free transfers:** sale and purchase at current prices (sale prices are already
   approximated this way). Each move uses one free transfer; moves beyond them cost 4 points
   each, shown as already taken.
5. **Advice starts from the new team.** The Decision page shows "Already made: Gomez →
   Gibbs-White" above any further advice. The headline counts only further moves, e.g. "You've
   made 2 transfers. Make no more. Captain Haaland." The chip plan, squad pages and price
   alerts use the new team too.
6. **Logged with the advice**, so its score is the team you actually had. Hits from moves
   you'd already made are counted in the advice's score (my call: the advice took them as given).

## Not covered
A chip you've activated but not yet played (Wildcard, Free Hit). Moves made under one would
still show hits. Say if you want that later.

## Done when
- Tests cover a valid move, a chain, every rejection above, an expired entry, a duplicate
  name needing `in_team`, and free transfers and hits.
- Re-running GW15 with Gomez → Gibbs-White and Isak → Barry listed gives "You've made 2
  transfers", no further moves and the same captain.
- Full test suite, replay totals and the frozen settings hash unchanged.
