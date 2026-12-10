# FPL v2 — Step 2: Baseline engine + validation harness (design)

Status: DRAFT, awaiting approval. Source: the v2 brief, sections 3, 6, 6a, 6b, 8.2.

## Intent
Build the naive-but-strong projector, a real-rules simulator and a backtest that
actually runs, so every later feature has to prove itself against numbers. The
headline numbers are the DefCon regime (2025-26 and 2026-27 so far). 2026-27 is
scored only with frozen settings.

## Decided by you
- **Availability filter in the backtest:** a minutes proxy. A player counts as flagged for GW N if he played 0 minutes in each of his team's last 2 matches before N. The live mode uses real FPL flags (status, chance of playing), logged from Step 1, and later checks the proxy against them.
- **Chips:** none in the Step 2 backtests, for the model and all baselines. The simulator still implements and tests the two-set chip rules for Step 5.
- **Transfer look-ahead:** tuned over {1, 3, 5} GWs with decay on 2023-24 to 2025-26 only, then frozen.
- **Approach:** gameweek-by-gameweek replay. The same projection code runs live and in the backtest.

## Approaches considered
1. **GW-by-GW replay with a time-limited data view (chosen).** The engine only ever sees GW<N, which makes the leak guard structural. It's slower (minutes per run), but there is one code path for live and backtest.
2. **Precomputed lagged feature table.** Fast and easy to inspect, but one wrong shift leaks the future, and live needs a second code path. Rejected.

## Data sources (`backtest/DATA_NOTES.md` records these, with commit SHAs)
| Season | Regime | Source | Notes |
|---|---|---|---|
| 2023-24 | pre_defcon | vaastav/Fantasy-Premier-League `gws/merged_gw.csv`, `players_raw.csv`, `fixtures.csv`, `teams.csv` | No CBIT stats. Max 2 banked FTs. |
| 2024-25 | pre_defcon | same | No CBIT stats. Max 5 banked FTs. |
| 2025-26 | defcon | same | CBIT, recoveries and `defensive_contribution` present. Max 5 FTs. |
| 2026-27 | defcon (holdout) | our own snapshots (`element_history`, `fixtures`, `players`) | GW1–14 now, growing weekly. The archive stops at GW10. |

- Downloaded once into `data/history/<season>/*.parquet` and committed, with the source commit SHA stored. Rows map to a canonical schema: `season, gw, fixture, element, code, position, team, opponent_team, was_home, kickoff_time, minutes, starts, total_points, goals_scored, assists, clean_sheets, goals_conceded, saves, bonus, bps, yellow_cards, red_cards, expected_goals, expected_assists, expected_goals_conceded, defensive_contribution (null pre-DefCon), value, selected, transfers_balance`.
- Players are linked across seasons by FPL `code`, because `element` ids change each season.
- **Not used:** the archive's `xP` column. It's unclear whether it was captured before or after the gameweek, which is a leak risk. A leak test is included: if `xP` correlates with GW-N actual points much more than with GW N-1 points, it stays out. If it passes, it may come back in Step 7 as a gated signal.
- **To verify while building:** whether 2025-26 had a one-off free-transfer top-up (AFCON). If confirmed, it goes in the season rules config; it affects the model and baselines equally.

## Rule regimes
`engine/rules.py` holds a per-season `SeasonRules`: regime, max banked FTs (2 or 5), DefCon on/off, chip sets (`None` before 2025-26, two sets after), budget 100.0, squad shape 2/5/5/3, max 3 per club. The current-season values are read from the API's `game_config.rules` (`squad_total_spend` 1000, `squad_team_limit` 3, `transfers_sell_on_fee` 0.5, `max_extra_free_transfers` 4, i.e. 5 banked). Every result table reports the pooled numbers **and** per-regime and per-season numbers.

## Projection engine (`engine/model/`), the naive baseline
Expected points for player p in GW N = Σ over p's fixtures in N of E[minutes] × per-90 points rate × fixture adjustment. A double gameweek sums its two fixtures; a blank has no fixtures, so it scores 0.
- **Per-90 rates:** goals, assists, bonus, saves (GK), yellow/red cards and DefCon hit rate. Each is a blend of the season to date and the last 6 appearances, weight `w_recent` (tuned on pre-holdout data only). Points per event come from FPL's own scoring table (`game_config.scoring` in the bootstrap), not hard-coded values. Today: goal GK 10 / DEF 6 / MID 5 / FWD 4; assist 3; clean sheet GK 4 / DEF 4 / MID 1 / FWD 0; appearance 1 (<60 min) or 2; −1 per 2 goals conceded for GK/DEF; DefCon 2 for outfield players (defcon regime only); yellow −1, red −3. The same table is used for older seasons except for DefCon (a small approximation; old-season actual points are always the real ones).
- **Goals/assists use xG/xA per 90**, not actual goals (a less noisy rate). Actual-goal regression is a Step 7 signal.
- **Clean sheet and goals conceded:** from opponent attack strength × own defence strength, using a Poisson model on team xG for/against so far this season, split home/away and shrunk to the league average early in the season. There are no FDR or FPL strength fields: they aren't archived per GW, so they'd leak.
- **Expected minutes (xMins):** P(start) × E[min | start] + P(sub) × E[min | sub], from the last 6 team matches (recency weighted), multiplied by the availability factor. Availability factor: proxy flag → 0 in the backtest; live: chance_of_playing / 100, and 0 for status in {i, s, u, n}.
- **Cold start:** at GW N ≤ 6, rates blend with the player's previous season (by `code`), with the prior's weight fading linearly to 0 by GW 7. No previous season: a positional prior by price band. Live also blends FPL's `ep_next` early in the season, as the brief asks. That part is unvalidated, because there is no leak-safe history of it.
- **Reasons:** every projection carries a short `why` (e.g. "0 min last 2 → excluded", "DGW", "xMins 62").

## Rules simulator (`engine/sim/`)
Squad of 15 with purchase prices. Sell price = purchase + floor((current − purchase) / 2) when the price has risen, otherwise the current price (in 0.1m units). Budget and bank tracking, FT banking capped by the season rules, −4 per extra transfer. Lineup validity: 1 GK, ≥3 DEF, ≥2 MID, ≥1 FWD. Autosubs in bench order for 0-minute starters, keeping the formation valid. Captain ×2, vice takes over if the captain played 0 minutes. The two-set chip rules are implemented (one chip per GW, first-half set expires at the GW19 deadline) but no Step 2 strategy plays them.

## Optimizer (`engine/opt/`)
`scipy.optimize.milp` (HiGHS, no extra install) for:
- best 15 under budget for a GW range (initial squad);
- best transfers given a squad: 0..k transfers, each extra beyond the free ones costing 4, objective = Σ over the look-ahead of decayed projected XI points.
The transfer policy only makes a hit if the projected gain minus 4 exceeds a margin `hit_margin` (tuned, start at 2). Banking a free transfer has value through the look-ahead. Lineup, captain (highest xPts) and vice (second) are chosen from projections, and the bench is ordered by xPts.

## Strategies compared in every run
- **model:** everything above.
- **B1 do nothing:** the model's GW1 squad, never transfers; lineup and captain chosen by the model each GW. This isolates transfer value.
- **B2 PPG × start rate:** projection = season points per game × start rate; greedy squad build; one free transfer per GW to the best projected gain; captain = highest projection.
- **B3 last-3 chaser:** projection = points over the last 3 GWs; same greedy rules as B2.

## Backtest harness (`backtest/`)
- `python -m backtest.run --regime defcon|pre_defcon|all [--seasons ...]` writes `backtest/results/<date>.md` and `.csv` with: pooled, per-regime and per-season total points; points by position (starting XI); transfers per GW; hit points; captain points; mean per-GW Spearman of projections vs actual points (players with ≥1 fixture); precision@20; gap to B1/B2/B3.
- `python -m backtest.ablate --feature <name>` switches one feature off (availability, xmins → flat 90×start rate, fixture → neutral, defcon → no DefCon term, captaincy → captain the highest-PPG player, transfer_policy → always use 1 FT on the best one-GW gain, no hits) and reports the paired points difference. The CI comes from a season-cluster bootstrap. Each season is resampled, and within a season blocks of 4 GWs are resampled, because 3–4 seasons alone give a near-useless CI. Per-season differences are always printed next to it.
- `python -m backtest.tune` tunes `w_recent`, the look-ahead and `hit_margin` on 2023-24 to 2025-26. It **refuses** to load 2026-27 (enforced in code and by a test) and writes `backtest/frozen.toml` with a hash. `backtest.run` scores 2026-27 only with `frozen.toml`, and its report states the frozen hash.
- **Leak guard:** `HistoryView(season, before_gw=N)` holds only rows with gw < N plus fixture schedules (no results) for gw ≥ N. A pytest builds features for GW N, scrambles every row with gw ≥ N, rebuilds and asserts the features are identical. It runs for several N and all model features.

## Live mode and the predictions log
`python -m jobs.predict` runs right after each pre_deadline snapshot (wired into `jobs.tick`). It builds a view from our own snapshots and writes to `predictions_log`: every player's projection, the recommended XI, bench order, captain, vice and transfers, with `model_version` = git SHA + frozen hash. After a `post_gw` snapshot, `jobs.score` fills `actual_points`. The dashboard is Step 6. Step 2 only makes sure the log is written and scored.

## Tests (`pytest -q`, CI-blocking)
- Rules simulator against hand-checked gameweeks: sell price (rise, fall, odd 0.1 rounding), FT banking caps of 2 and 5, hits, autosubs keeping formation, the vice rule, the 3-per-club cap and the budget.
- Leak guard (scramble test), plus "tune refuses 2026-27".
- DefCon points from CBIT/CBIRT thresholds (DEF ≥10 CBIT; MID/FWD ≥12 CBIRT; capped at 2), checked against 2025-26 rows where `defensive_contribution` is known.
- Double/blank GW projection (sum and zero).
- Chip-window logic (GW19 expiry, one per GW, no carry-over).
- Optimizer: valid squads; never breaks budget or club limits.

## CI
- `ci.yml` keeps running `pytest -q` on every push.
- New `backtest.yml`: weekly (Mon 04:10 UTC) plus manual. Runs `python -m backtest.run --regime defcon` and uploads `backtest/results/*` as a build artifact.

## Acceptance (brief 8.2)
`pytest -q` passes; `backtest.run --regime all` completes on all four seasons; the results table shows the model and the three baselines side by side, per regime and per season; the ablation table exists for the six features; `predictions_log` has GW15 rows written by the live path. I'll show you the numbers before Step 3.

## My calls (please check)
- `scipy` added as a dependency (for the MILP).
- Past-season data committed to the repo as parquet (~10 MB).
- Bootstrap = season-cluster plus 4-GW blocks within seasons; per-season numbers always shown.
- B1 uses the model's lineup and captain each GW (so it isolates transfers only).
- Team strength from rolling xG, not FPL strength/FDR (those aren't archived per GW).

## Not in Step 2
EO, Protect/Chase, differentials (Step 4). Chip strategy (Step 5). Any UI. Set pieces, the overrides file, ensemble inputs (Step 7).
