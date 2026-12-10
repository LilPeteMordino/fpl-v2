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

## Chip logic head-to-head (2026-12-10, backtest/results/chip_compare_2026-12-10.md)

Same simulator, rules and projections for every variant. Points per season vs no chips:

| Chip logic | 4-week sight | Full sight (hindsight) |
|---|---|---|
| v2 "best week" | −16 [−118, +80] | −14 [−123, +71] |
| v1 calendar rules | −8 [−92, +83] | +3 [−86, +109] |

None is validated. Under v2's rules, v1's chip logic adds +3/season even with hindsight,
against about +44/season in v1's own backtest. That suggests most of v1's chip gain came
from its looser harness: two chip sets in every season, no sell-on fee, and full sight
of the fixture list.
Chips earn about +40/season in their own weeks, yet the season total barely moves, so
something else is costing points. The prime suspect is the Wildcard rebuild (to test in Step 5).

### With the Wildcard switched off (chip_compare_2026-12-10_no_wildcard.md)

| Chip logic | 4-week sight | Full sight |
|---|---|---|
| v2 "best week" | +31 [−11, +88] | +32 [−1, +77] |
| v1 calendar rules | +28 [+2, +80] | +31 [+1, +84] |

Free Hit, Bench Boost and Triple Captain on their own add about +30/season under any of the four
timing logics. Adding the Wildcard costs about 40–45/season, because the weekly transfer engine
already does what a Wildcard would. Verdict: TC/BB/FH play is **borderline validated**
(v1 timing CI just above 0). Wildcard rebuilds as built today are **harmful**. A Wildcard
that is not just a full rebuild is a Step 5 question.
