# Chip case studies, 2026-12-11

- code `a07a7ad`, frozen settings `48874e2ab16b`. Seasons: 2025-26, 2026-27 (2026-27 to date: holdout, frozen settings only).
- Live configuration: the "best week" rule (engine/opt/chips.py), the final fixture list, wildcard off. Both runs start from the same GW1 squad.
- **Case studies, not statistics**: a season has three chip weeks per half.
- `projected` = what the rule expected the chip to add that week; `actual` = what it added (TC: captain points; BB: bench points; FH: vs the normal team).

## Season points

| season | live_chips | model | difference |
|---|---|---|---|
| 2025-26 | 2115 | 2086 | 29 |
| 2026-27 | 793 | 773 | 20 |

## Every chip played

| season | chip | gw | projected | actual | actual_minus_projected |
|---|---|---|---|---|---|
| 2025-26 | Bench Boost | 2 | 2.2 | 0 | -2.2 |
| 2025-26 | Triple Captain | 6 | 9.3 | 16 | 6.7 |
| 2025-26 | Free Hit | 13 | 6.9 | 17 | 10.1 |
| 2025-26 | Bench Boost | 33 | 14 | 9 | -5 |
| 2025-26 | Free Hit | 36 | 19.4 | 20 | 0.6 |
| 2025-26 | Triple Captain | 37 | 6.7 | 6 | -0.7 |
| 2026-27 | Bench Boost | 6 | 6 | 7 | 1 |
| 2026-27 | Triple Captain | 7 | 7.2 | 13 | 5.8 |

GWs scored: 2025-26 to GW38, 2026-27 to GW14.