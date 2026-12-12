# Step 7: Facts and alerts (short design)

Status: approved 12 Dec 2026.

## Why
Recon on 2023-24 to 2025-26 (2026-27 untouched) found no extra signal worth adding to the
model, and a test too noisy to prove a small one: even knowing exactly who wouldn't play each
week changed season totals by +72, −98 and +10. So Step 7 adds no signal. It makes the app use
facts FPL already publishes, and facts the user knows.

| Signal | Recon result |
|---|---|
| Bench order | Perfect hindsight is worth 6–12 points a season; points-if-he-plays gave −14, 0, +8 |
| Goals vs xG, short rest, price | No better at ranking players |
| Heavy transfers out | Predicts not playing; among those who played it added nothing. Live flags cover it |
| Penalties, price timing | No history to test on |

## What changes
1. **Availability per gameweek.** Today FPL's "chance of playing next round" is applied to all
   5 weeks ahead, so a one-match ban or a knock counts for five.

   | FPL says | Next GW | Later GWs |
   |---|---|---|
   | 75 / 50 / 25% chance | that chance | 100% |
   | "Suspended until" a date | 0 for matches before the date | 100% from the date |
   | "Expected back" a date | 0, until FPL raises his chance | 100% from the date |
   | "Unknown return date", or left the club | 0 | 0 |

   A date is compared with each fixture's kick-off day. A player back from injury still has
   lower expected minutes, because the minutes model counts the games he missed.
2. **Loan rules.** A player FPL lists as unable to face his parent club is out for that match
   (Garnacho GW16, Grealish GW18, Marmoush GW19). If he is in the squad, an alert says so.
3. **Suspension risk.** An alert on the Decision page for squad players and advised buys who
   are one yellow card from a ban. No change to points.
4. **Price alerts.** Squad alerts exist already. Added: an advised buy likely to rise, and an
   advised sale likely to fall. Uses FPL's own prediction, marked "unvalidated".
5. **Overrides file.** `overrides.toml` in the repo root, editable on GitHub from a phone:

   ```toml
   [[player]]
   name = "Saka"          # as shown in the app; add team = "ARS" if two share a name
   gw = 16                # one week, or [16, 18] for a range; it then expires by itself
   plays = 50             # % chance he plays; replaces FPL's figure for those weeks
   note = "Manager hinted he'll be rested"
   ```

   - Leave out `plays` to show only a note. Penalty news is note-only: a points effect would
     be an untested guess.
   - Saving the file reworks the Decision, Chips, My Team and Explorer pages in a few minutes,
     without waiting for the next refresh.
   - An active override shows as an alert and in the player's "why". A name that doesn't
     match, or a value that isn't valid, shows a warning and is ignored. It never stops a run.

## How it is built
- One function turns flags, dates, loans and overrides into a chance per player and fixture,
  which the projection multiplies in. Transfers, captain, chips and My Team all read it.
- Rejected: correcting points after the projection. Each page would need the same correction.
- The backtest and the Track Record replay use their own minutes rule, so past numbers and the
  frozen settings must not move. A test pins this.

## Not included
No change to the projection formula, bench order or frozen settings. No outside projections.

## Done when
- Tests cover each row above, double gameweeks, unreadable dates and a broken overrides file.
- Replay totals are unchanged (model 793 to GW14).
- The user sees the GW16 advice before and after, with every player whose points changed.
- Shown as a correction, not a validated gain: past injury flags don't exist to test on.

## Timing
Merged after the GW15 deadline (12 Dec 13:30 UTC), so today's advice doesn't shift late on.
