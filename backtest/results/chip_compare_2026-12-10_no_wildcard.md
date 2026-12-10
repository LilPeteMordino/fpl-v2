# Chip logic head-to-head, 2026-12-10

- code `223bfb0`, frozen settings `48874e2ab16b`; every variant starts from the model's GW1 squad and uses the same projections, transfers and real rules (sell-on fee, chip allowance per season, hits, FT banking, autosubs).
- `4wk`: doubles/blanks visible 4 GWs ahead. `full`: the final fixture list, including doubles not yet announced at the time (hindsight).
- v1 rules: backtest/v1_chips.py. v2 rule: engine/opt/chips.py.

## Season points

| season | model | v2_rule_4wk_noWC | v2_rule_full_noWC | v1_rule_4wk_noWC | v1_rule_full_noWC |
|---|---|---|---|---|---|
| 2023-24 | 2239 | 2216 | 2258 | 2275 | 2271 |
| 2024-25 | 2484 | 2543 | 2543 | 2508 | 2508 |
| 2025-26 | 2086 | 2153 | 2115 | 2136 | 2152 |
| 2026-27 | 773 | 793 | 793 | 773 | 773 |
| Total | 7582 | 7705 | 7709 | 7692 | 7704 |

## Points added by chips (variant minus no-chip model)

Mean per season with 95% CI (season-cluster 4-GW block bootstrap). Paths split after the first chip, so this is the whole effect. `chip_week_points` = what TC/BB/FH added in their own weeks (Wildcards excluded).

| variant | 2023-24 | 2024-25 | 2025-26 | 2026-27 | mean_per_season | ci_lo | ci_hi | chip_week_points |
|---|---|---|---|---|---|---|---|---|
| v2_rule_4wk_noWC | -23 | 59 | 67 | 20 | 30.8 | -10.8 | 88.3 | 208 |
| v2_rule_full_noWC | 19 | 59 | 29 | 20 | 31.8 | -1 | 76.5 | 185 |
| v1_rule_4wk_noWC | 36 | 24 | 50 | 0 | 27.5 | 1.7 | 79.8 | 139 |
| v1_rule_full_noWC | 32 | 24 | 66 | 0 | 30.5 | 1.0 | 84.0 | 145 |

## Chip weeks

| season | chip | v1_rule_4wk_noWC | v1_rule_full_noWC | v2_rule_4wk_noWC | v2_rule_full_noWC |
|---|---|---|---|---|---|
| 2023-24 | Bench Boost | GW34 | GW34 | GW25 | GW25 |
| 2023-24 | Free Hit | GW29 | GW29 | GW10 | GW37 |
| 2023-24 | Triple Captain | GW28 | GW37 | GW7 | GW38 |
| 2024-25 | Bench Boost | GW33 | GW33 | GW24 | GW24 |
| 2024-25 | Free Hit | GW29 | GW29 | GW33 | GW33 |
| 2024-25 | Triple Captain | GW25 | GW25 | GW25 | GW25 |
| 2025-26 | Bench Boost | GW33 | GW36 | GW2, GW33 | GW2, GW33 |
| 2025-26 | Free Hit | GW34 | GW34 | GW13, GW26 | GW13, GW36 |
| 2025-26 | Triple Captain | GW6, GW26 | GW6, GW33 | GW6, GW36 | GW6, GW37 |
| 2026-27 | Bench Boost | - | - | GW6 | GW6 |
| 2026-27 | Triple Captain | - | - | GW7 | GW7 |

## Chip-week points (TC: captain points; BB: bench points; FH: vs normal team)

| season | chip | v1_rule_4wk_noWC | v1_rule_full_noWC | v2_rule_4wk_noWC | v2_rule_full_noWC |
|---|---|---|---|---|---|
| 2023-24 | Bench Boost | 3 | 3 | 2 | 6 |
| 2023-24 | Free Hit | 18 | 18 | 17 | 6 |
| 2023-24 | Triple Captain | 8 | 4 | 10 | 6 |
| 2024-25 | Bench Boost | 10 | 10 | 23 | 23 |
| 2024-25 | Free Hit | 24 | 24 | 36 | 36 |
| 2024-25 | Triple Captain | 20 | 20 | 20 | 20 |
| 2025-26 | Bench Boost | 10 | 25 | 15 | 9 |
| 2025-26 | Free Hit | 23 | 23 | 34 | 37 |
| 2025-26 | Triple Captain | 23 | 18 | 31 | 22 |
| 2026-27 | Bench Boost | - | - | 7 | 7 |
| 2026-27 | Triple Captain | - | - | 13 | 13 |