# Feature validation status

Source: `backtest/results/ablation_all_all.md` (2026-12-10, frozen settings `48874e2ab16b`).
Rule (brief §6): a feature is **validated** only if its paired 95% CI is above zero;
otherwise it stays in but is labelled **unvalidated** wherever the UI shows it.

| Feature | Mean / season | 95% CI | Status | Note |
|---|---|---|---|---|
| transfer_policy (5-GW look-ahead, hit margin, FT threshold) | +131 | [+6, +257] | **validated** | Biggest single effect, as the v1 backtests suggested |
| fixture adjustment (rolling-xG team strength) | +89 | [+27, +175] | **validated** | Positive in all 4 seasons |
| DefCon term | +39 pooled; **+109 (2025-26), +48 (2026-27)** | [0, +108] pooled | **validated in the defcon regime** | 0 by construction in pre-DefCon seasons, which drags the pooled CI to 0 |
| xMins model | +33 | [−53, +104] | unvalidated | Beats the flat start rate in 3 of 4 seasons |
| availability proxy (backtest only) | +22 | [−39, +85] | unvalidated | Live uses real FPL flags, logged from Step 1, to check later |
| captaincy (xPts vs season PPG) | +7 | [−19, +33] | unvalidated | Both rules usually pick the same player |

Known weakness: at GW1 the model can pick goalkeepers who started last season but are
backups now (2026-27: Dubravka, Davies). The model sells them after 2 matches with 0 minutes.
A pre-season minutes signal is a Step 7 candidate.

## Chips (added 2026-12-10)

`model_chips` uses a "best projected week" chip rule (engine/opt/chips.py). Doubles and blanks
are visible 4 GWs ahead, and nothing is tuned. Compared with the same model playing no chips:
mean **−16 points per season, 95% CI [−118, +80]**, so the rule is **unvalidated**.
By season: −5, −134, +35, +41 (2026-27 holdout).
Weak spot: the Wildcard is compared only with playing it next week, so it fires at GW2 in
every season, when the pre-season squad looks most improvable. Chip timing is redone
properly in Step 5 (chip planner).
