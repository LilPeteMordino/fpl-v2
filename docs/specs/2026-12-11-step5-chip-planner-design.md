# FPL v2 — Step 5: Chip and wildcard planner (design)

Status: APPROVED 2026-12-11. Source: the v2 brief, section 5 ("Chip and wildcard
planner"), 6a.5 (chip backtests as case studies), 7 ("Chips" page, "chip flag for the
week") and 8.5.

## Intent
Chips are a few big, one-off swings, and the timing is where rank is won or lost. Step 5
gives you a Chips page: a season calendar of what each chip would be worth in each week,
a wildcard planner, a Free Hit planner and a "what if I play chip X in week Y" view. The
Decision Screen's chip tile gets a real flag. The engine advises on Free Hit, Bench Boost
and Triple Captain, because the backtest supports that. The wildcard is yours to call;
the planner shows the numbers.

## Decided by you
- **Option A: advise, you decide the wildcard.**
  - The Decision Screen flags Free Hit, Bench Boost or Triple Captain in the week the
    Step 2 rule picks (this week is the best week left for that chip, plus the crunch rule
    when chips that expire together outnumber the weeks left).
  - The wildcard never triggers itself. Its planner shows the gain from rebuilding and the
    cost of waiting.
  - Evidence (backtest/results/chip_compare_2026-12-10*.md, frozen settings): the rule
    without the wildcard added about +31 points a season (95% range −11 to +88). The same
    rule with the automatic wildcard came to about −16 a season.
- **Approach 1: worked out ahead.** A job computes the whole chip plan after each
  snapshot and saves it as a file. The app only reads it. The what-if is a lookup.
- **The baseline is simulated transfers.** "Without the chip" means the engine's normal
  recommended transfers played forward week by week to GW38, with free transfers
  banking (the same `recommend` used live, one call per week, about 0.4 s each). A
  wildcard in week Y is compared with the squad you would realistically have by Y, not
  today's squad held unchanged. Freezing today's squad was turned down because it makes
  every later wildcard look better than it is. The simulated squads are also the squads
  Bench Boost and Triple Captain are valued on in later weeks.
- From earlier steps: Python 3.12, engine and UI kept separate, the Floodlight look,
  frozen model settings (horizon 5, decay 0.85), sell value approximated by now_cost,
  2026-27 is the holdout.

## Facts checked at design time (2026-12-11)
- The API `chips` field holds 8 chips: Wildcard GW2–19 and GW20–38, Free Hit GW2–19 and
  GW20–38, Bench Boost GW1–19 and GW20–38, Triple Captain GW1–19 and GW20–38. No Assistant
  Manager. This matches the brief.
- You have played all four first-half chips (TC GW3, FH GW9, WC GW13, BB GW14). Nothing
  can be played until GW20, so until then the page works in preview mode.
- The fixture list to GW38 has no doubles or blanks yet. Every fixture has a GW.
- Projecting every player to GW38 takes 0.2 s. A Free Hit solve takes under 0.1 s. A
  5-week wildcard solve takes about 2 s.

## Goals
- Chip windows and chips used are read from the API (`chips`, `my_chips`), never
  hardcoded. If the API's windows change, the planner follows.
- A season calendar from the next GW to GW38: doubles and blanks per GW (which teams),
  and for every chip you still hold, its projected value in each week of its window.
  The top 3 weeks per chip are marked. Weeks where two chips have their best week are
  marked as a clash (one chip per GW).
- Triple Captain value per week = the projected captain's xPts. Bench Boost value per
  week = the projected bench's xPts. Both use the simulated squad for that week (this
  week: your squad after this week's recommended transfers).
- Free Hit planner: for each week in the window, the best legal 15 for that one week
  (same budget: bank + squad sell values), its XI, captain and gain over your own team.
  The top 3 weeks show the full team. The card states that your squad comes back the
  next week, so the gain is that week's only. The gain is measured against your squad as
  it stands that week before that week's transfers, as `decide` does (if you Free Hit,
  you don't make those transfers).
- Wildcard planner: the best legal 15 over the next 5 GWs (frozen horizon and decay)
  from the first week the wildcard can be played. It shows ins and outs against your
  squad, the projected gain over the simulated transfer plan, the same gain estimated one
  week later, and the difference as "cost of waiting a week". It also shows Bench Boost
  values for the weeks after, using the wildcard squad (the common wildcard-then-Bench
  Boost pairing).
- The calendar has a wildcard column too (value per week against the simulated plan,
  top 3 marked), labelled "your call". It is information only; the Decision Screen tile
  never flags or lists the wildcard.
- What-if: pick a chip and a week in its window. The page shows what that chip is worth
  there, and for each other chip you hold, its best week and value before and after
  (that week is now blocked; after a wildcard, Bench Boost and Triple Captain are
  valued on the wildcard squad).
- Decision Screen chip tile:
  - Flag week: "Play Bench Boost this week: +8.1 pts projected. Best week left for it."
  - Other weeks: the current text, plus the best upcoming week for each of Free Hit,
    Bench Boost and Triple Captain you hold.
  - A link to the Chips page.
- The plan is saved per snapshot (`data/chips/<season>/<ts>.json` plus `latest.json`), so
  every call can be checked against what happened.

## Non-goals
- No automatic wildcard, ever.
- No chained what-ifs beyond wildcard-then-Bench Boost/Triple Captain (approach 2 was
  turned down).
- No chip scoring dashboard. Projected-vs-actual chip results go in Track Record (Step 6).
- No new projection model. Far weeks use the same model with the known fixtures.
- No change to transfers, captaincy or the rank layer.

## Anti-goals
- A flag that fires on a week the rule would not pick (the screen and the backtest must
  use the same code).
- Numbers for far weeks shown as if they were as reliable as next week's.
- A Chips page that is slow or breaks on a phone.
- Hardcoded chip rules that silently go wrong next season.

## Approaches considered
1. **Worked out ahead by the job (chosen).** Fits Steps 3 and 4 (jobs compute, app
   displays), loads instantly, every plan is logged. Cost: what-ifs are limited to what
   was precomputed (4 chips × at most 19 weeks).
2. **Worked out in the app on demand.** Any what-if, including chains, but several
   seconds per Free Hit or wildcard answer, the app stops being display-only, and
   nothing it shows is logged.
3. **Both.** Two code paths for chained what-ifs that come up perhaps twice a season.

## Design
### Engine: `engine/chips/` (new)
- `windows.py`: chip windows from the API `chips` table and chips played from `my_chips`
  → which chips you hold, each one's window and its expiry. Replaces the hardcoded
  per-half logic for live use. `engine/sim/chips.py` (the backtest's rules simulator)
  stays as it is.
- `calendar.py`: fixture counts per team per GW → doubles and blanks; per-chip value per
  week; top-3 weeks; clashes.
- `planner.py`: Free Hit per week, wildcard (first week and one week later, plus one
  rebuild per week of its window for the what-if), what-if table, and the flag.
- `baseline.py`: the simulated transfer plan — `recommend` run week by week from the next
  GW to GW38, carrying the squad, bank and banked free transfers forward. One squad per
  week; used by every chip's value and by the wildcard comparison.
- The flag calls the existing `engine.opt.chips.decide` with the wildcard switched off
  (`wc_now=None`), so the screen and the backtest use one rule.
- Look-ahead (my call): live uses the fixture list as FPL has published it, for both the
  flag and the calendar (`sight=None`), so the tile and the calendar always agree. The
  backtest's 4-week sight existed only to avoid seeing doubles before they were
  announced; with full sight the rule scored +31.8 a season against +30.8, so nothing
  is lost.
- Projections: the same `project` call as the live recommendation, extended from the
  next GW to GW38.

### Job
- Runs in `after_snapshot`, next to the decision. A failure prints a GitHub warning and
  keeps the last plan; it never blocks the decision.
- Where the flag is worked out (my call): the decision job computes this week's flag
  itself by calling the planner's flag function, so the tile never reads a stale chip
  file. The Chips page shows when its plan was made, with a note if it is older than
  the decision.
- Writes `data/chips/<season>/<ts>.json` and `latest.json` (schema 1) atomically.
- Target run time: under 2 minutes (about 19 transfer plans at about 0.4 s and about 19
  wildcard solves at about 2 s each).

### App
- A second page, "Chips", reached from a nav link in the header of both pages.
- Sections in order: your chips (held/used, windows); calendar (GW rows × chips, value
  shading, DGW/BGW marks, top-3 and clash marks); wildcard card; Free Hit card; what-if.
- The what-if uses two Streamlit selectboxes (chip, week) styled to match; the result is
  rendered from the plan file.
- Far weeks (more than 5 GWs ahead) are shown in a muted style with a note that they
  are rough. An "Unvalidated" tag sits on the wildcard and what-if cards, like Step 4's.
- The Decision Screen tile changes as described in Goals and links to the page.

## Validation (shown before moving on)
- Tests: chip windows read from API data (including a made-up season with different
  windows); doubles and blanks; Free Hit and wildcard squads are legal (15 players,
  2/5/5/3, at most 3 per club, within budget); the what-if blocks the chosen week; the
  flag matches `decide` on the same inputs; the simulated plan banks free transfers
  (max 5) and keeps the squad legal each week.
- Backtest case studies on 2025-26 and 2026-27 (the two-set seasons), using the live
  configuration (wildcard off): chip weeks picked, projected vs actual chip-week points.
  The model's no-chip total stays 6,809.
- Real run on the current data: run time, the GW20–38 calendar, the wildcard and Free
  Hit cards, screenshots at desktop 1280 and phone 375, page load under 2 s.

## Left to the builder
- File and function names inside `engine/chips/`, the exact JSON field names, CSS.
- How the calendar shading scales (it must read as "more is better" at a glance).
