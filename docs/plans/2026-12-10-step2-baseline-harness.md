# Step 2 Implementation Plan

> Executed natively in this session. Spec: `docs/specs/2026-12-10-step2-baseline-harness-design.md`.

**Goal:** naive projector + real-rules simulator + walk-forward backtest with baselines, ablations, a frozen holdout and a live predictions log.

## Global constraints
- `engine/` never imports `backtest/`, `jobs/` or streamlit. Live and backtest share `engine.model.project`.
- Model code only receives a `HistoryView`; it never touches season tables directly.
- 2026-27 is loaded by `backtest.tune` → raises `HoldoutError`.
- Prices are in 0.1m integer units throughout (1000 = £100.0m).

## Review focus
1. Player transferred between clubs mid-season → team for GW N = team of his latest row before N, else roster team.
2. Player leaves the league (no roster row at N) while in our squad → scores 0 and is sellable at last known price.
3. A DGW where a player plays one fixture and blanks the other → minutes summed for autosub purposes.
4. Captain blanks (0 min) and vice also 0 → no multiplier.
5. Budget after price falls → MILP stays feasible (the current squad is always a feasible solution).

## Tasks
1. **History data** (`engine/history/vaastav.py`, `engine/history/canonical.py`, `engine/history/own.py`): download 2022-23 (prior only) … 2025-26 into `data/history/<season>/{gws,fixtures,players}.parquet` in canonical schema; 2026-27 from own snapshots. `load_season(season) -> SeasonData`. Tests: schema, team-per-row derivation, DGW rows.
2. **Rules + scoring** (`engine/rules.py`, `engine/scoring.py`): `SeasonRules`, `defcon_hit(position, cbi, tackles, recoveries)`, `points_from_stats(row)`. Tests: DefCon thresholds; reconstruct 2025-26 `total_points` from stats ≥ 99%.
3. **View + leak guard** (`engine/view.py`): `HistoryView(season_data, prior_data, before_gw)` exposing `past`, `roster(gw)`, `schedule(gws)`. Test: scramble GW≥N, features identical.
4. **Model** (`engine/model/{rates,minutes,teams,project}.py`): `project(view, gws, cfg, availability=None) -> DataFrame[element, gw, xpts, xmins, why]`. Tests: DGW sum, blank 0, proxy flag → 0, cold start.
5. **Simulator** (`engine/sim/{squad,gameweek,chips}.py`): sell price, FT banking, hits, autosubs, captain/vice, chips. Hand-checked tests.
6. **Optimizer** (`engine/opt/milp.py`): `pick_squad`, `best_transfers`, `pick_lineup`. Tests: validity, budget, club cap, current squad feasible.
7. **Backtest** (`backtest/{data,strategies,runner,metrics,run,ablate,tune}.py`, `backtest/DATA_NOTES.md`, `backtest/frozen.toml`): strategies model/B1/B2/B3, metrics, reports, bootstrap. Test: tune refuses holdout; a 3-GW smoke run.
8. **Live** (`jobs/predict.py`, `jobs/score.py`, hooked into tick): write and score `predictions_log`. Test on golden data.
9. **CI** (`.github/workflows/backtest.yml`) and real runs: tune → freeze → run all → ablate → report.
