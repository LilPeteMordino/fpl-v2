# Step 4 Rank Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** EO from two post-deadline manager samples, Protect/Chase captaincy with expected rank change, a differential finder, all on the Decision Screen and logged for later scoring.

**Architecture:** A new hourly job samples 1,000 managers near your rank and 1,000 from the top 10k after each deadline and stores their picks (no names, no entry ids) under `data/ownership/`. Pure modules in `engine/rank/` estimate next-GW EO, simulate the GW 5,000 times against the near-you sample, and pick differentials. `engine/rank/layer.py` assembles that into a `rank` block that `build_decision` puts into a schema-2 payload; the Floodlight template draws it.

**Tech Stack:** Python 3.12, pandas, numpy, pyarrow parquet, SQLite, Jinja2, Streamlit, GitHub Actions.

**Spec:** `docs/specs/2026-12-11-step4-rank-layer-design.md`

## Global Constraints

- Transfers are unchanged: the optimiser and frozen settings (`backtest/frozen.toml`) are not touched; backtest totals stay identical (model 6,809 on 2023-24..2025-26).
- Never store other managers' names, team names or entry ids. Stored sample columns: `group, idx, rank, total, element, position, multiplier, chip`.
- No 2026-27 data in the points table (holdout).
- Sample: 1,000 managers per group (20 random pages × 50); near band ±500,000 places around your latest overall rank; top band pages 1–200; seed = `season_start_year * 100 + gw` (+1 for the top group).
- Sample due once per GW, first time `now >= deadline + 20 min` for the latest started event only.
- Simulation: 5,000 draws, seed fixed per call; rank change scale = band managers ÷ sampled managers; positive = you climb.
- Protect = best p10; Chase = best p90 if a different player, else "No real chase option this week"; Recommended = higher mean of the two.
- Differentials: max 5, EO near you < 10%, xMins ≥ 75 next GW, best next-5 xPts, affordable with one transfer in the same position, 3-per-club respected.
- Variance badge from P(≥10 pts next GW): Low < 8%, Medium 8–15%, High > 15%.
- Every new block is tagged **Unvalidated** on screen.
- Copy: "Ownership sample arrives after the GW{n} deadline." when there's no sample; footer "captain model: {pct}% right last GW".
- Failures in the rank layer never block a snapshot or a decision file: the decision falls back to `rank = null`, logged as `::warning::`.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push.
- Test command: `PYTHONPATH=. "$USERPROFILE/.venvs/fpl-v2/Scripts/python.exe" -m pytest -q`.

## Review Focus

1. **No usable sample** (first week, sample job failed, or the newest sample is older than the previous GW): `rank_context` returns `None` and the screen shows the Step 3 captain card plus the "arrives after" line, not an error card. Test in Task 7.
2. **Your rank unknown** (no `my_gw_history` rows yet, e.g. GW1): the near group is skipped and recorded as skipped in the meta; the top group still runs; `rank_context` returns `None` for the sim but EO-top still shows. Test in Task 3.
3. **A sampled manager returns 404 / has no picks**: skipped and counted in meta `skipped`; the sample still writes if ≥ 80% of the target succeeded, else the job fails without writing (retried next hour). Test in Task 3.
4. **xPts outside the points table's bands** (doubles, a 15-xPts outlier, 0): drawn from the nearest band (clamped). Test in Task 4.
5. **FPL updating mid-sample** (`GameUpdating`): no partial files written; exit 0; next hourly run redoes it. Test in Task 3.

---

### Task 1: Standings endpoint

**Files:**
- Modify: `engine/ingest/endpoints.py`, `engine/ingest/validate.py`
- Test: `tests/test_endpoints.py`, golden `tests/golden/standings.json` (one real page, with `player_name` and `entry_name` replaced by "x")

**Interfaces:**
- Produces: `league_standings(c: FplClient, league_id: int, page: int) -> dict` (path `leagues-classic/{league_id}/standings/?page_standings={page}`); `OVERALL_LEAGUE = 314`; validation name `"standings"` requiring top-level `standings` and each result `entry, rank, total`.

- [ ] **Step 1:** Record the golden page (`page_standings=1`, anonymise names). Write `test_league_standings_validates` (fake client returns golden → returns dict with 50 results) and `test_league_standings_missing_field_raises` (drop `total` from one result → `SchemaError`).
- [ ] **Step 2:** Run; expect FAIL (`league_standings` not defined).
- [ ] **Step 3:** Implement; add `"standings": ["standings"]` to `TOP_LEVEL` and a results check `["entry", "rank", "total"]` in `validate`.
- [ ] **Step 4:** Run the file; PASS. Full suite green.
- [ ] **Step 5:** Commit "Step 4: overall-league standings endpoint".

### Task 2: Sample maths (pure)

**Files:**
- Create: `engine/rank/__init__.py`, `engine/rank/sample.py`
- Test: `tests/test_rank_sample.py`

**Interfaces:**
- Produces:
  - `band_pages(rank: int | None, half_width: int = 500_000, per_page: int = 50) -> tuple[int, int] | None` — inclusive page range for ranks `[max(1, rank-half), rank+half]`; `None` when rank is None.
  - `TOP_PAGES = (1, 200)`
  - `draw_pages(lo: int, hi: int, n: int, seed: int) -> list[int]` — `n` distinct pages (all of them if fewer exist), sorted.
  - `picks_rows(group: str, idx: int, rank: int, total: int, picks_payload: dict) -> list[dict]` — rows with exactly the stored columns; `chip` = `active_chip` or `None`.
  - `eo_table(picks: pd.DataFrame) -> pd.DataFrame` — per `group, element`: `owned` (share of managers with the player in their 15), `captain` (share with multiplier ≥ 2), `eo` (sum of multipliers ÷ managers, so bench = 0, captain = 2, TC = 3). Shares are 0–1.

- [ ] **Step 1:** Tests:
  - `band_pages(3_550_000)` → `(61_000, 81_000)` (page p holds ranks `(p-1)*50+1 … p*50`); `band_pages(120_000)` → `(1, 12_400)`; `band_pages(None) is None`.
  - `draw_pages(1, 200, 20, seed=202615)` deterministic, 20 distinct, within range; `draw_pages(1, 5, 20, 1) == [1,2,3,4,5]`.
  - `picks_rows(...)` keys are exactly `{"group","idx","rank","total","element","position","multiplier","chip"}` (no `entry`, no names).
  - `eo_table`: 2 managers; A has X as captain (2), B has X on bench (0) → owned 1.0, captain 0.5, eo 1.0; TC multiplier 3 counts 3.
- [ ] **Step 2:** Run; FAIL (module missing).
- [ ] **Step 3:** Implement with `numpy.random.default_rng(seed).choice(..., replace=False)`.
- [ ] **Step 4:** PASS; suite green.
- [ ] **Step 5:** Commit "Step 4: sample maths".

### Task 3: Sample job and workflow

**Files:**
- Create: `jobs/sample.py`, `.github/workflows/sample.yml`
- Test: `tests/test_sample_job.py`

**Interfaces:**
- Consumes: Task 1 `league_standings`, Task 2 functions, `ep.entry_picks`, `ep.bootstrap`, `latest_table(root, "my_gw_history")`.
- Produces:
  - `sample_due(now: datetime, events: list[dict], root: Path) -> int | None` — latest event with `deadline + 20 min <= now` whose `ownership/<season>/gw<N>_meta.json` is missing.
  - `run_sample(root: Path, now: datetime, client, gw: int, season: str, my_rank: int | None, log=print) -> Path | None` — writes `data/ownership/<season>/gw<N>.parquet` (picks), `gw<N>_eo.parquet` (`eo_table` output), and last `gw<N>_meta.json`: `{gw, season, taken_at, my_rank, seed, groups: {near|top: {n, skipped, lo_rank, hi_rank, band_managers}}, captain_hit_rate}`. `band_managers` = `hi_rank - lo_rank + 1` where the ranks come from the first and last row of the band's pages (`(lo_page-1)*50+1`, `hi_page*50`). Returns `None` (writes nothing) when < 80% of a run group succeeded.
  - `captain_hit_rate(picks: pd.DataFrame, xpts: Mapping[int, float]) -> float | None` — share of near-group managers whose captain is their highest-xPts XI player (multiplier ≥ 1); xPts for GW N from `predictions_log` `player` rows for that GW, falling back to the newest decision file's XI/bench (`None` if neither).
  - `main()` — bootstrap, `sample_due`, `run_sample`, then `jobs.decide.write_decision` (in its own try, `::warning::` on failure); `GameUpdating` → exit 0.
- Workflow: cron `"41 * * * *"` plus `workflow_dispatch`; `timeout-minutes: 90`; concurrency group `ownership-sample`; commits `data/ownership data/decisions` with message `data: ownership sample GW{n}` using the refresh workflow's pull-rebase-push retry loop.

- [ ] **Step 1:** Tests, with a fake client serving golden standings (ranks rewritten per page) and golden picks:
  - `test_sample_due_after_20_min` (deadline + 19 min → None; + 21 → gw; meta exists → None).
  - `test_run_sample_writes_three_files_without_names` (columns of `gw<N>.parquet` exactly the stored set; meta groups n = 1,000 each with a 20-page fake).
  - `test_rank_unknown_skips_near_group` (my_rank None → meta `groups.near.skipped == "rank unknown"`, top written).
  - `test_missing_managers_skipped_and_counted` (5% 404 → written, `skipped == 50`); `test_too_many_missing_writes_nothing` (25% 404 → returns None, no files).
  - `test_game_updating_leaves_no_files` (client raises `GameUpdating` midway → no files; `main` returns 0).
  - `test_captain_hit_rate` (3 managers, 2 captain their top-xPts → 0.667).
- [ ] **Step 2:** Run; FAIL.
- [ ] **Step 3:** Implement; collect all rows in memory and write at the end (tmp + `os.replace`), meta last. Workflow file.
- [ ] **Step 4:** PASS; suite green.
- [ ] **Step 5:** Commit "Step 4: ownership sample job and workflow".

### Task 4: Empirical points table

**Files:**
- Create: `engine/rank/points.py`, `engine/rank/points_table.parquet` (generated, committed)
- Test: `tests/test_rank_points.py`

**Interfaces:**
- Produces:
  - `BAND = 0.5`
  - `build_points_table(seasons=("2023-24","2024-25","2025-26")) -> pd.DataFrame` — columns `position, band, points, n`. For each season and GW, `project(HistoryView.build(data, gw, prior), [gw], frozen_cfg)` gives xpts per element; join actual GW `total_points` (summed over fixtures, 0 if no fixture); `band = floor(xpts / BAND)`.
  - `PointsTable(df)` with `draw(positions: Sequence[str], xpts: Sequence[float], n_draws: int, rng) -> np.ndarray[int]` shape `(len(players), n_draws)`; band clamped to the position's min/max band present; and `haul_prob(position: str, xpts: float, threshold: int = 10) -> float`.
  - `load_points_table() -> PointsTable` (reads the committed parquet).
  - `python -m engine.rank.points` rebuilds the parquet and prints rows, bands per position, and mean actual vs mean xpts per position.

- [ ] **Step 1:** Tests on a tiny hand-built table: draw shape; draws for a band only contain that band's points; xPts 15.0 and −1.0 clamp to the top/bottom band (no KeyError); `haul_prob` for a band with points [0, 12, 2, 10] = 0.5; same rng seed → same draws. Plus `test_points_table_has_no_holdout` (the committed parquet's build note / a `seasons` column contains no `2026-27`).
- [ ] **Step 2:** FAIL.
- [ ] **Step 3:** Implement; build the parquet (expect ~60k player-GWs → a few hundred rows of `position, band, points, n`).
- [ ] **Step 4:** PASS; record the rebuild's printout in the ledger (calibration check: mean actual within ±0.3 of mean xpts per position).
- [ ] **Step 5:** Commit "Step 4: empirical points table".

### Task 5: Next-GW EO estimate

**Files:**
- Create: `engine/rank/eo.py`
- Test: `tests/test_rank_eo.py`

**Interfaces:**
- Consumes: Task 2 `eo_table`.
- Produces:
  - `predicted_captains(picks: pd.DataFrame, xpts: Mapping[int, float]) -> pd.DataFrame` — per `group, idx`: the XI (multiplier ≥ 1) element with max xPts; ties broken by lower element id.
  - `estimate_eo(picks: pd.DataFrame, own_then: Mapping[int, float], own_now: Mapping[int, float], xpts: Mapping[int, float]) -> pd.DataFrame` — columns `element, group, owned, captain, eo` for the coming GW. Owned = sampled owned × (`own_now/own_then`), capped at 1.0 (ratio 1 when `own_then` is 0 or missing). Captain = share of the group whose predicted captain is the element (from current sampled XIs). `eo = owned + captain`. Elements not in the sample: `owned = own_now × (group mean sampled/overall ratio)`, captain 0. `own_*` are overall `selected_by_percent / 100`; `own_then` from the newest `players` snapshot at or before the sampled deadline, `own_now` from the latest.

- [ ] **Step 1:** Tests: captain prediction picks the max-xPts starter, never a bench player; scaling (sampled 0.40, overall 0.20 → 0.30 gives 0.60); cap at 1.0; unseen element gets scaled overall ownership; `eo == owned + captain`.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS; suite green.
- [ ] **Step 5:** Commit "Step 4: next-GW EO estimate".

### Task 6: Rank simulation and Protect/Chase

**Files:**
- Create: `engine/rank/sim.py`
- Test: `tests/test_rank_sim.py`

**Interfaces:**
- Consumes: Task 4 `PointsTable`, Task 5 `predicted_captains`.
- Produces:
  - `simulate_rank(my_xi: list[int], candidates: list[int], my_total: int, field: pd.DataFrame, field_captain: Mapping[int, int], field_total: Mapping[int, float], info: pd.DataFrame, table: PointsTable, scale: float, n_draws: int = 5000, seed: int = 0) -> pd.DataFrame` — `field` = near-group picks (`idx, element, multiplier`); `info` = `element, position, xpts, unavailable` (unavailable → always 0). One draw matrix for the union of players. Your score for candidate c = Σ XI + draw[c]. Field score per idx = Σ its XI (multiplier ≥ 1, multiplier treated as 1) + draw[its predicted captain]. Ties count half. Returns per candidate `element, mean, p10, p90` (in managers, rounded to nearest 1,000).
  - `pick_protect_chase(sim: pd.DataFrame, xpts: Mapping[int, float]) -> dict` — `{"protect": el, "chase": el | None, "recommended": "protect"|"chase"}`; ties → higher xPts.

- [ ] **Step 1:** Tests:
  - Same seed → identical output.
  - Every field manager has your XI and the same captain → every candidate's mean is 0 when it's that captain (`abs(mean) < scale`).
  - Captain owned by nobody in the field has `p90 - p10` wider than one captained by everybody.
  - `pick_protect_chase`: hand-built sim frame → protect = max p10, chase = max p90; chase equals protect → `chase None`; recommended = higher mean.
  - Unavailable player always draws 0.
- [ ] **Step 2:** FAIL. **Step 3:** Implement, vectorised (draws `(players, n)`, field via index arrays). **Step 4:** PASS; time one call with 1,000 managers × 5,000 draws (< 5 s) and ledger it.
- [ ] **Step 5:** Commit "Step 4: rank simulation, Protect/Chase".

### Task 7: Differentials and the rank context

**Files:**
- Create: `engine/rank/differentials.py`, `engine/rank/layer.py`
- Test: `tests/test_rank_layer.py`

**Interfaces:**
- Consumes: Tasks 4–6, `LiveRecommendation` (`gw, projections, squad, xi, captain, vice, bank`), tables `players, teams, fixtures, my_gw_history, live`.
- Produces:
  - `find_differentials(proj: pd.DataFrame, players: pd.DataFrame, squad: list[int], bank: int, eo_near: Mapping[int, float], table: PointsTable, gw: int, k: int = 5) -> list[dict]` — rules from Global Constraints. `eo_near` here is a 0–1 share (threshold 0.10); the output converts it to a percent. Sell value proxy = owned player's `now_cost` (the engine already notes sell prices are approximated). Each item: `id, name, pos, team, price, eo_near, xpts5, xmins, haul_pct, variance, replaces` (the owned lowest-xPts player in that position whose sale makes it affordable).
  - `rank_context(root: Path, rec, now: datetime) -> dict | None` — loads the newest `ownership/<season>/gw<N>*`; returns `None` if none exists or `N < rec.gw - 1`. Field totals = sampled `total` + each idx's GW N score from its picks × the latest `live` points for GW N (multiplier as stored, no autosubs). My total = latest `my_gw_history.total_points`. Returns `{"sample": {gw, n_near, n_top, taken_at, captain_hit_rate}, "eo": {element: {"near": %, "top": %}}, "captain": {"protect": {...}, "chase": {...}|None, "recommended": ...}, "differentials": [...]}`. Percent values rounded to 1 dp. Each pick block: `id, xpts, eo_near, eo_top, captain_eo_near, captain_eo_top, rank_mean, rank_p10, rank_p90`. If the near group was skipped: `captain` is `None`, the rest stays.

- [ ] **Step 1:** Tests on a tmp data root with a 3-manager sample:
  - `find_differentials`: respects budget, club limit (a 4th club player excluded), EO threshold; empty list when nothing qualifies; max 5; `variance` bands at 8% and 15%.
  - `test_rank_context_none_without_sample` and `test_rank_context_none_when_sample_stale` (sample GW 12 for rec.gw 15).
  - `test_rank_context_near_skipped_keeps_eo` (meta near skipped → captain None, eo present).
  - `test_rank_context_shape` (keys as above; protect in rec.xi).
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS; suite green.
- [ ] **Step 5:** Commit "Step 4: differentials and rank context".

### Task 8: Payload v2 and the screen

**Files:**
- Modify: `engine/decision.py`, `jobs/decide.py`, `app/render.py`, `app/templates/decision.html.j2`, `app/static/floodlight.css`
- Test: `tests/test_decision.py`, `tests/test_decide.py`, `tests/test_render.py`, golden `tests/golden/decision_gw15_v2.json`

**Interfaces:**
- Consumes: Task 7 `rank_context`.
- Produces:
  - `build_decision(..., rank: dict | None = None)`; `SCHEMA_VERSION = 2`. Adds `ownership` (= `rank["sample"]` or `None`); every player entry gets `eo_near`, `eo_top` (or `None`); `captain` gains `protect`, `chase`, `recommended` blocks (names, fixture, why added) when `rank["captain"]`; when Recommended is Chase, the existing `captain`/`vice` fields, the XI `role` flags and the headline switch to it (vice = highest-xPts other XI player); `differentials` list (fixture text for next GW added).
  - `make_decision` calls `rank_context` inside try/except → `rank=None` with `::warning::rank layer failed: ...`.
  - The predictions log (`jobs/predict.py`) logs the final captain/vice from the payload's recommended pick: `write_predictions` takes the payload's captain id when a decision payload is passed (`payload=` kwarg), so the screen and log still agree.
  - Template: captain card two columns (Protect | Chase) with xPts, "EO {near}% near you · {top}% top 10k", rank change formatted `+120k` / `−40k` / `±0`, a p10–p90 range bar, a lime Recommended chip, and an Unvalidated tag in the header; phone stacks them. EO line under each transfer and pitch/list player. "Differentials worth a look" section after transfers. Footer: "Ownership sample: GW{n}, {near} + {top} managers, taken {age}; captain model: {pct}% right last GW". No sample → Step 3 card + "Ownership sample arrives after the GW{gw-1} deadline."
  - `render` accepts schema 1 and 2.
- [ ] **Step 1:** Tests:
  - `build_decision` with `rank=None` equals the v1 golden except `schema` and the new null keys.
  - With a rank dict where Chase is recommended: headline names the Chase player, XI `role` C moves, vice is the next-best.
  - Render v2: contains "Protect", "Chase", "Recommended", "Unvalidated", "near you", "Differentials worth a look"; rank change formats (`+120k`, `−40k`, `±0`); escaping of a differential name `<b>`.
  - Render v1 file still renders (no "Protect").
  - `make_decision` with `rank_context` raising → payload written, `ownership is None`.
  - Predictions log captain equals payload captain when Chase is recommended.
- [ ] **Step 2:** FAIL. **Step 3:** Implement; regenerate the v2 golden from the saved GW15 fixture. **Step 4:** PASS; suite green; app test still passes.
- [ ] **Step 5:** Commit "Step 4: payload v2 and Protect/Chase screen".

### Task 9: Rank log and scoring

**Files:**
- Modify: `engine/store/db.py`, `jobs/predict.py`, `jobs/score.py`
- Test: `tests/test_db.py`, `tests/test_decide.py`

**Interfaces:**
- Produces: table `rank_log (id INTEGER PK, created_at, gw, snapshot_ts, model_version, kind TEXT CHECK (kind IN ('protect','chase','differential')), element_id, payload_json, actual_rank_change REAL, in_range INTEGER, scored_at)`.
  - `write_predictions(..., payload=None)` inserts protect/chase/differential rows from `payload` when it has a rank block.
  - `score_predictions` also scores `rank_log` for finished GWs: `actual_rank_change = overall_rank(gw-1) - overall_rank(gw)` from `my_gw_history`; `in_range` = 1/0 on the row whose `element_id` is your actual captain (`my_picks` for that GW, `is_captain`), `NULL` on others.
- [ ] **Step 1:** Tests: schema created on an existing db (CREATE IF NOT EXISTS); rows written from a v2 payload; scoring sets the change and `in_range` only on the captain's row; v1 payload writes no rank rows.
- [ ] **Step 2:** FAIL. **Step 3:** Implement. **Step 4:** PASS; suite green.
- [ ] **Step 5:** Commit "Step 4: rank log and scoring".

### Task 10: Live run and acceptance numbers

**Files:** none new (README "Rank layer (Step 4)" section: what the sample is, the workflow, the Unvalidated tag).

- [ ] **Step 1:** Run `python -m jobs.sample` locally against the live API for GW15 only if the GW15 deadline has passed; otherwise run `run_sample` on GW14 (picks are public) into a scratch data root. Record: sample sizes, skipped, run time, top-10 EO for both groups, captain hit rate.
- [ ] **Step 2:** Spot-check 3 sampled managers' picks against the FPL site by rank (no names recorded).
- [ ] **Step 3:** Write a decision with the sample, render it, screenshot desktop 1280 and phone 375 in the browser pane; measure load time (< 2 s).
- [ ] **Step 4:** Full suite; backtest unchanged (`python -m backtest.run --regime pre_defcon` model total equals the frozen result for those seasons).
- [ ] **Step 5:** Commit "Step 4: README"; final whole-branch review; report numbers to you.
