# Backtest data notes

## Seasons
| Season | Regime | Source | GWs | Players | DefCon stats | Use |
|---|---|---|---|---|---|---|
| 2022-23 | pre_defcon | vaastav/Fantasy-Premier-League @ `7ca01d38` | 1–38 | 778 | no | prior for 2023-24 only |
| 2023-24 | pre_defcon | same | 1–38 | 865 | no | tuning + results |
| 2024-25 | pre_defcon | same | 1–38 | 784 | no | tuning + results |
| 2025-26 | defcon | same | 1–38 | 841 | yes | tuning + results (headline) |
| 2026-27 | defcon | our own pipeline (`element_history` from `element-summary`) | 1–latest finished | 679+ | yes | **holdout**: frozen settings only |

The archive's 2026-27 stops at GW10, so we use our own data for the current season.

## Verified facts
- **Scoring:** rebuilding `total_points` from raw stats with FPL's scoring table matches 100% of rows in 2023-24, 2024-25 and 2025-26, and in 2026-27 from our own data (test: `tests/test_rules_sim.py`).
- **DefCon:** the archive's `defensive_contribution` equals CBIT (DEF: clearances+blocks+interceptions + tackles) and CBIRT (MID/FWD: + recoveries) on every 2025-26 row. Points: 2 when DEF ≥10 or MID/FWD ≥12, capped at 2.
- **The pre-DefCon seasons have no CBIT/CBIRT stats,** so DefCon cannot be rebuilt there and is not invented (brief 6a option a).
- **2024-25 Assistant Manager chip rows** (position `AM`) are dropped.
- **Banked free transfers:** cap 2 in 2022-24, cap 5 from 2024-25 (`game_config.rules.max_extra_free_transfers = 4`).
- **2025-26 AFCON:** free transfers reset to 5 for GW16 ([premierleague.com](https://www.premierleague.com/en/news/4461660/fpl-managers-to-have-five-free-transfers-on-saturday-all-you-need-to-know)).
- **Prices:** the archive's `value` per GW is used as the GW-N deadline price; for a player who blanks at N, his last known price is used.

## Gaps and how they are handled
- **No archived availability flags** (status, chance of playing). The backtest uses a minutes proxy instead: 0 minutes in each of the team's last 2 matches means out. Live mode uses real flags.
- **No per-GW FDR or FPL team strength history.** Team strength comes from rolling xG for and against in the season so far.
- **The archive's `xP` column is not used** (unclear whether it was captured before or after the GW).
- **Chips are not played by any strategy in Step 2;** the simulator supports them.
- **Projections use the 2026-27 scoring table for every season.** This only matters for GK goals, if the value differed earlier. Actual points are always the real ones.
