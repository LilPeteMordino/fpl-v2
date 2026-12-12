# Step 7: Facts and Alerts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the live projection use FPL's dates, loan rules and the user's overrides match by match, and add the missing alerts.

**Architecture:** One pure module turns flags, news dates, loan rules and overrides into a chance of playing per (player, fixture). `project()` multiplies it in, so every page that reads the projection gets it. `jobs.tick` notices a changed overrides file and reworks the pages.

**Tech Stack:** Python 3.12, pandas, `tomllib` (standard library), pytest, Jinja2, GitHub Actions. No new dependencies.

**Spec:** [2026-12-12-step7-facts-alerts-design.md](../specs/2026-12-12-step7-facts-alerts-design.md)

## Global Constraints
- No change to the projection formula, bench order, frozen settings (hash `48874e2ab16b`) or any backtest or replay number (model 793 to GW14).
- Backtest modes `availability="proxy"` and `"off"` must give identical output.
- 2026-27 is the holdout: nothing here is tuned on it.
- Price alerts are marked "unvalidated". Price predictions never change transfer advice.
- Penalty and other notes never change points.
- A bad overrides file never stops a run.
- Tests read real data only through `tests/pinned.py`. `python -m jobs.*` writes to the real `data/`, so rehearsals call the write functions on a scratch root.
- Branch `step7-facts-alerts`. Never push. Merge only on the user's word, after 12 Dec 13:30 UTC.

## Decisions made while planning
- **FPL's return date is the match day he is back for** (checked: all 22 dated injuries and bans fall on a match day of his team). So a fixture on the date counts as back.
- **Date against flag, next GW only.** 11 players are "Expected back" on their GW15 match day while FPL gives them 0% for it. For injuries, FPL's chance wins in the next GW and the date applies after it. For bans the date wins, because a ban's end is fixed.
- **Overrides live in `overrides.toml` beside the data folder** (the repo root). The unused `overrides/` folder from Step 1 (an empty CSV and its README) is removed.
- **Changed-file check in `jobs.tick`**, not a separate job: GitHub can drop a queued run when another one arrives, and the next tick then still catches the change.

## Review Focus
1. Phone keyboards type curly quotes, which are invalid TOML: the file should still load.
2. A date that has passed ("Expected back 12 Dec" read on 14 Dec) must not be read as next year.
3. A double gameweek where he misses only the first match: he keeps the second match's points.
4. Two players sharing a name (18 such names) with no team given: a warning, never a guess.
5. An override saved after the pre-deadline run: the logged predictions must match the advice shown.

---

### Task 1: Chance of playing per match

**Files:** Create `engine/model/availability.py`; modify `engine/model/project.py`, `engine/live.py`, `engine/decision.py` (`player_why`); test `tests/test_availability.py`, `tests/test_model.py`, `tests/test_live.py`

**Interfaces — produces:**
- `return_date(news: str | None, asof: date) -> date | None`
- `loan_gws(scout_risks) -> set[int]` (a JSON string, list or missing value; unreadable gives an empty set)
- `fixture_availability(players: DataFrame, sched: DataFrame, next_gw: int, asof: date, overrides=()) -> DataFrame` with columns `element, fixture, factor, note`, only for rows where `factor != 1` or an override applies. `sched` is `HistoryView.schedule(...)`.
- `project(view, gws, cfg, availability: DataFrame | None)`; output gains `avail_note: str`. With `"given"`, `avail` is the mean factor over that GW's fixtures, and 1.0 for a blank.
- `LiveInputs.avail` becomes that DataFrame, built in `load_inputs` for GW to 38. `asof` is the newest snapshot's date.
- `live_availability` and `minutes_model`'s `availability` argument are removed; the factor is applied per fixture in `project` to `e_min`, `p60` and `p_play`.

- [ ] **Step 1: Capture today's numbers** on pinned data at `NOW`: the sum of GW15 `xpts` from `project_gws`, and GW15 `xpts` for ids 12, 372, 204, 411. Keep them as constants for Step 2.
- [ ] **Step 2: Write the failing tests**

```python
D = date(2026, 12, 11)
@pytest.mark.parametrize("news,asof,want", [
    ("Thigh injury - Expected back 20 Dec", D, date(2026, 12, 20)),
    ("Suspended until 19 Dec", D, date(2026, 12, 19)),
    ("Hamstring injury - Expected back 1 Feb", D, date(2027, 2, 1)),
    ("Knee injury - Expected back 12 Dec", date(2026, 12, 14), date(2026, 12, 12)),  # passed
    ("Knee injury - Expected back 30 Dec", date(2027, 1, 2), date(2026, 12, 30)),
    ("Knee injury - Unknown return date", D, None),
    ("Has joined Hull on loan until January", D, None),
    ("Expected back 31 Feb", D, None), ("", D, None), (None, D, None)])
def test_return_date(news, asof, want): assert return_date(news, asof) == want
```

  `fixture_availability` on one team playing fixture 1 (GW15, 13 Dec), 2 (GW16, 20 Dec), 3 (GW16, 23 Dec), 4 (GW17, 27 Dec), with next GW 15. Expected factors in that order:

| Test | Status, chance, news | Factors |
|---|---|---|
| `test_fit` | a, none | no rows |
| `test_doubt_next_gw_only` | d, 75 | .75, 1, 1, 1 |
| `test_injury_unknown` | i, 0, unknown | 0, 0, 0, 0 |
| `test_injury_date_midweek` | i, 0, back 23 Dec | 0, 0, 1, 1 |
| `test_injury_back_on_next_match_day` | i, 0, back 13 Dec | 0, 1, 1, 1 |
| `test_ban_ends_on_next_match_day` | s, 0, until 13 Dec | 1, 1, 1, 1 |
| `test_ban_without_date` | s, 0, "Suspended" | 0, 0, 0, 0 |
| `test_left_club` | u, 0, "Has joined X" | 0, 0, 0, 0 |
| `test_loan` | a, `loan_ineligible` GW15 | 0, 1, 1, 1 |
| `test_ineligible_status` | n, 0, with that same loan entry | 0, 1, 1, 1 |

  Also: a fixture with no kick-off time uses that GW's earliest known kick-off. Unreadable `scout_risks` changes nothing. Notes read `"75% chance of playing"`, `"flagged out"`, `"out until 20 Dec"`, `"can't face his parent club"`.

  On pinned data:
  - `test_next_gw_numbers_unchanged`: GW15 sum and the four players equal Step 1's values (1e-9).
  - `test_later_weeks_corrected`: Saka (12) and Mac Allister (372) are 0 in GW15 and above 0 in GW16; João Pedro (165) is 0 in all five; Garnacho is 0 in GW16 and above 0 in GW17.
  - `test_double_gw_one_match_missed`: GW16 `xpts` equals the second match's points alone.
  - `test_backtest_modes_ignore_availability`: `"proxy"` and `"off"` give the same output with and without the frame.
- [ ] **Step 3: Run** `pytest tests/test_availability.py tests/test_model.py -q`. Expected: FAIL, `availability` module missing.
- [ ] **Step 4: Implement.** The year in `return_date` is the one that puts the date nearest to `asof`. `_why` and `player_why` use `avail_note` when it is set, else today's text. Update `test_live_availability_factor` to the new function.
- [ ] **Step 5: Run the same tests, then** `pytest tests/test_live.py -q`. Expected: PASS, except that `test_recommend_unchanged_by_refactor` may fail, because later weeks now differ. If it does, list which players' points caused it before changing the pinned values, and carry both versions to Task 6.
- [ ] **Step 6: Commit** `Step 7: chance of playing worked out per match`

### Task 2: Overrides file

**Files:** Create `engine/overrides.py`, `overrides.toml`; delete `overrides/`; modify `engine/model/availability.py`, `engine/live.py`; test `tests/test_overrides.py`

**Interfaces — produces:**
- `Override(element: int, name: str, gw_from: int, gw_to: int, plays: float | None, note: str)`; `plays` is 0 to 1
- `load_overrides(path: Path, players: DataFrame, teams: DataFrame, next_gw: int) -> tuple[list[Override], list[str]]`: active or future entries, then problems in plain words
- `overrides_path(data_root) -> Path` = `Path(data_root).resolve().parent / "overrides.toml"`
- `overrides_hash(data_root) -> str`: first 12 hex characters of the file's SHA-256, `"none"` if there is no file
- `LiveInputs.overrides: list[Override]` and `LiveInputs.override_problems: list[str]`

- [ ] **Step 1: Write the failing tests**
  - `test_reads_spec_example`: the design's Saka example gives element 12, weeks 16 to 16, `plays == 0.5` and the note.
  - `test_names`: "saka" and "Sesko" (for Šeško) match; "Wilson" gives a problem naming the teams to choose from; `team = "BRE"` settles it.
  - `test_range_and_expiry`: `gw = [16, 18]` covers three weeks; `gw = 14` with next GW 15 is dropped with no problem.
  - `test_curly_quotes`: the example typed with “ ” loads the same.
  - `test_bad_entries`, each ignored with one problem naming the player while the other entries still load: `plays` of 150, `"half"` or `true`; `gw` missing, 39 or `[18, 16]`; unknown key `play`; neither `plays` nor `note`; no `name`; an unknown name.
  - `test_broken_file`: invalid TOML gives `[]` and one problem with the line number. `test_missing_file`: `([], [])`.
  - `test_two_entries_same_week`: the later one wins, with a problem saying so.
  - `test_override_beats_flag`: `plays = 100` on an injured player gives factor 1 that week only; `plays = 0` on a fit one gives 0; note-only leaves the factor alone. The note reads `"your override: 50% to play. <note>"`.
- [ ] **Step 2: Run** `pytest tests/test_overrides.py -q`. Expected: FAIL, module missing.
- [ ] **Step 3: Implement.** Parse the text as typed; swap curly quotes for straight ones only if that fails. Match names on lower case with accents removed. Never raise.
- [ ] **Step 4: Write `overrides.toml`:** comments only, with the design's example commented out and one line per field.
- [ ] **Step 5: Run the tests.** Expected: PASS. **Commit** `Step 7: overrides file`

### Task 3: Alerts

**Files:** Modify `engine/decision.py`, `jobs/decide.py`, `app/templates/decision.html.j2`, `app/static/` CSS; test `tests/test_decision.py`, `tests/test_render.py`

**Interfaces:** `build_alerts(squad, xi, players, proj_gw, *, ins=(), outs=(), gw=None, last_gw=None, overrides=(), problems=())`. `squad` is the squad after the advised moves, as now. An alert may carry `"tag": "unvalidated"`. `LiveRecommendation` gains `overrides` and `override_problems` (default empty lists), and `decision.meta` gains `overrides` (the hash).

- [ ] **Step 1: Write the failing tests** for this copy, in this order:

| Case | Level | Text |
|---|---|---|
| File problem | warn | `Overrides file: <problem>` |
| Active in the look-ahead | info | `Your override: Saka 50% to play in GW16. <note>` (note-only: `Your note on Saka (GW16): <note>`) |
| Injury, doubt, rotation | warn | as now |
| In squad, loan rule this GW | warn | `Garnacho can't play in GW16: he can't face his parent club.` |
| `suspension_risk`, in squad | warn | `Tavernier and De Cuyper are one yellow card from a ban.` |
| Squad, not a buy, likelihood ≤ −4 | warn, tagged | `<names> very likely to fall in price soon.` |
| Squad, not a buy, likelihood −2 or −3 | warn, tagged | `<names> likely to fall in price.` |
| Squad, not a buy, likelihood ≥ 2 | info, tagged | `<names> likely to rise in price.` |
| Buy, likelihood ≥ 2 | warn, tagged | `Buying <name>? Likely to rise in price soon.` |
| Sale, likelihood ≤ −2 | warn, tagged | `Selling <name>? Likely to fall in price soon.` |

  Also: "No injuries or doubts" still shows when only the other kinds of alert exist; a singular name reads "is one yellow card from a ban"; a loan player gets no second rotation alert; the render shows "Unvalidated" beside tagged alerts only and escapes HTML in a note.
- [ ] **Step 2: Run** `pytest tests/test_decision.py tests/test_render.py -q`. Expected: FAIL on the new cases.
- [ ] **Step 3: Implement.** Reuse the existing Unvalidated tag style. Change `test_alerts_thresholds` only for −3, which moves from "very likely" to "likely".
- [ ] **Step 4: Run the tests.** Expected: PASS. **Commit** `Step 7: suspension, loan, price and override alerts`

### Task 4: My Team, Explorer and player pages

**Files:** Modify `engine/pages/players.py`, `engine/pages/team.py`, `jobs/board.py`, `app/templates/player.html.j2`, `app/templates/explorer.html.j2`; test `tests/test_pages_players.py`, `tests/test_pages_team.py`, `tests/test_pages_view.py`

**Interfaces:** board player rows gain `avail_note: str`, the first non-empty `avail_note` in the look-ahead as `"GW16: can't face his parent club"`. It stays `""` when it only repeats FPL's flag (a doubt, or out). Board schema stays 1; pages treat a missing key as `""`.

- [ ] **Step 1: Write the failing tests:** My Team's reason ends with the note; the player page shows it under the news; the Explorer dot's tooltip includes it; a board without the key still renders on all three pages.
- [ ] **Step 2: Run** `pytest tests/test_pages_players.py tests/test_pages_team.py tests/test_pages_view.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement, run again.** Expected: PASS. **Commit** `Step 7: overrides and loan rules shown on player pages`

### Task 5: Rework when the overrides file changes

**Files:** Modify `jobs/tick.py`, `.github/workflows/refresh.yml`; test `tests/test_tick_overrides.py`, `tests/test_workflows.py`

**Interfaces:** `overrides_changed(root: Path) -> bool`: the file's hash differs from `decisions/latest.json`'s `meta.overrides`. A decision without the key counts as changed, so the first tick after the merge reworks everything once. `main()` calls `after_snapshot("overrides", root, now)` when nothing is due and it returns True.

- [ ] **Step 1: Write the failing tests**
  - `test_changed_file_triggers_rework`: edit the file, tick with nothing due: decision, chips and board are rewritten; a second tick does nothing.
  - `test_no_rework_when_snapshot_due`: the normal run already covers it; called once.
  - `test_dry_run_only_reports`.
  - `test_rework_after_pre_deadline_logs_predictions`: when the newest snapshot is `pre_deadline` and that deadline is still ahead, the new predictions are logged; after a daily snapshot they are not.
  - `test_scoring_uses_last_run`: with two logged runs for one GW, live accuracy uses the later one. If it doesn't today, fix it here.
  - `test_refresh_runs_on_overrides_push`: `refresh.yml` has a `push` trigger on `main` limited to `overrides.toml`, and the Tick step runs for it.
- [ ] **Step 2: Run** `pytest tests/test_tick_overrides.py tests/test_workflows.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement, run again.** Expected: PASS. **Commit** `Step 7: saving the overrides file updates the pages`

### Task 6: Validation and docs

**Files:** Modify `README.md`

- [ ] **Step 1: Full suite:** `pytest -q`. Expected: all pass.
- [ ] **Step 2: Backtest and replay unchanged:** rebuild the track on a scratch root. Expected: model 793, you 764, average 735, and frozen hash `48874e2ab16b`.
- [ ] **Step 3: Before and after,** main against the branch, on the newest snapshot: transfers, captain, gain, chip call, and every player whose five-week total moved by 0.5 or more, with the reason. Run it for GW16 once a snapshot from after the GW15 deadline exists; until then use GW15 and say so.
- [ ] **Step 4: Rehearse** a tick on a scratch root with a real override, a misspelt name and a broken file. Record the run time (28 s before).
- [ ] **Step 5: Look at** the Decision, My Team, Explorer and player pages in the browser at desktop and phone width.
- [ ] **Step 6: README:** how to edit `overrides.toml` on GitHub from a phone, the availability rules, and that this is a correction, not a backtested gain. **Commit** `Step 7: README`
- [ ] **Step 7: Whole-branch review** by one fresh reviewer (`opus`), then the results to the user.
