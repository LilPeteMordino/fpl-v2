# Chip logic head-to-head, 2026-12-10

- code `e9eadb1`, frozen settings `48874e2ab16b`; every variant starts from the model's GW1 squad and uses the same projections, transfers and real rules (sell-on fee, chip allowance per season, hits, FT banking, autosubs).
- `4wk`: doubles/blanks visible 4 GWs ahead. `full`: the final fixture list, including doubles not yet announced at the time (hindsight).
- v1 rules: backtest/v1_chips.py. v2 rule: engine/opt/chips.py.

## Season points

| season | model | v2_rule_4wk | v2_rule_full | v1_rule_4wk | v1_rule_full |
|---|---|---|---|---|---|
| 2023-24 | 2239 | 2234 | 2247 | 2272 | 2317 |
| 2024-25 | 2484 | 2350 | 2350 | 2398 | 2398 |
| 2025-26 | 2086 | 2121 | 2116 | 2162 | 2163 |
| 2026-27 | 773 | 814 | 814 | 717 | 717 |
| Total | 7582 | 7519 | 7527 | 7549 | 7595 |

## Points added by chips (variant minus no-chip model)

Mean per season with 95% CI (season-cluster 4-GW block bootstrap). Paths split after the first chip, so this is the whole effect. `chip_week_points` = what TC/BB/FH added in their own weeks (Wildcards excluded).

| variant | 2023-24 | 2024-25 | 2025-26 | 2026-27 | mean_per_season | ci_lo | ci_hi | chip_week_points |
|---|---|---|---|---|---|---|---|---|
| v2_rule_4wk | -5 | -134 | 35 | 41 | -15.8 | -118.0 | 80 | 180 |
| v2_rule_full | 8 | -134 | 30 | 41 | -13.8 | -123.0 | 70.8 | 175 |
| v1_rule_4wk | 33 | -86 | 76 | -56 | -8.2 | -91.8 | 82.8 | 147 |
| v1_rule_full | 78 | -86 | 77 | -56 | 3.2 | -86.2 | 108.8 | 144 |

## Chip weeks

| season | chip | v1_rule_4wk | v1_rule_full | v2_rule_4wk | v2_rule_full |
|---|---|---|---|---|---|
| 2023-24 | Bench Boost | GW34 | GW37 | GW6 | GW32 |
| 2023-24 | Free Hit | GW29 | GW29 | GW29 | GW37 |
| 2023-24 | Triple Captain | GW28 | GW34 | GW7 | GW38 |
| 2023-24 | Wildcard | GW26 | GW32 | GW2, GW20 | GW2, GW20 |
| 2024-25 | Bench Boost | GW33 | GW33 | GW24 | GW24 |
| 2024-25 | Free Hit | GW29 | GW29 | GW33 | GW33 |
| 2024-25 | Triple Captain | GW25 | GW25 | GW25 | GW25 |
| 2024-25 | Wildcard | GW6, GW31 | GW6, GW31 | GW2, GW21 | GW2, GW21 |
| 2025-26 | Bench Boost | GW7, GW33 | GW7, GW36 | GW14, GW37 | GW14, GW37 |
| 2025-26 | Free Hit | GW34 | GW34 | GW8, GW36 | GW8, GW36 |
| 2025-26 | Triple Captain | GW15, GW26 | GW15, GW33 | GW6, GW26 | GW6, GW33 |
| 2025-26 | Wildcard | GW6, GW31 | GW6, GW31 | GW2, GW20 | GW2, GW20 |
| 2026-27 | Bench Boost | GW7 | GW7 | GW11 | GW11 |
| 2026-27 | Free Hit | - | - | GW10 | GW10 |
| 2026-27 | Triple Captain | - | - | GW7 | GW7 |
| 2026-27 | Wildcard | GW6 | GW6 | GW2 | GW2 |

## Chip-week points (TC: captain points; BB: bench points; FH: vs normal team)

| season | chip | v1_rule_4wk | v1_rule_full | v2_rule_4wk | v2_rule_full |
|---|---|---|---|---|---|
| 2023-24 | Bench Boost | 8 | 14 | 6 | 13 |
| 2023-24 | Free Hit | 20 | 18 | 22 | 19 |
| 2023-24 | Triple Captain | 8 | 3 | 10 | 6 |
| 2023-24 | Wildcard | 0 | 0 | 0 | 0 |
| 2024-25 | Bench Boost | 14 | 14 | 13 | 13 |
| 2024-25 | Free Hit | 25 | 25 | -2 | -2 |
| 2024-25 | Triple Captain | 20 | 20 | 20 | 20 |
| 2024-25 | Wildcard | 0 | 0 | 0 | 0 |
| 2025-26 | Bench Boost | 21 | 24 | 13 | 13 |
| 2025-26 | Free Hit | 19 | 19 | 46 | 46 |
| 2025-26 | Triple Captain | 9 | 4 | 23 | 18 |
| 2025-26 | Wildcard | 0 | 0 | 0 | 0 |
| 2026-27 | Bench Boost | 3 | 3 | 16 | 16 |
| 2026-27 | Free Hit | - | - | 0 | 0 |
| 2026-27 | Triple Captain | - | - | 13 | 13 |
| 2026-27 | Wildcard | 0 | 0 | 0 | 0 |