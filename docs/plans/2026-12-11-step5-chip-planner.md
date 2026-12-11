# Step 5 Chip and Wildcard Planner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Chips page (calendar, wildcard planner, Free Hit planner, what-if) computed by a job after every snapshot, plus a real chip flag on the Decision Screen tile.

**Architecture:** New pure package `engine/chips/` reads chip windows from the API, simulates the normal transfer plan forward to GW38 (the baseline), values every held chip in every week of its window against that baseline, and assembles a JSON plan. `jobs/chips.py` writes it after each snapshot; the decision job computes this week's flag itself through `engine.opt.chips.decide` (wildcard off, full sight). The Streamlit app gains a second page that only reads the plan file.

**Tech Stack:** Python 3.12, pandas, numpy, scipy MILP (existing `solve_squad`), Jinja2, Streamlit.

**Spec:** `docs/specs/2026-12-11-step5-chip-planner-design.md`

## Global Constraints

- Chip windows and chips used come from the API tables `chips` (`name, start_event, stop_event`) and `my_chips` (`name, event`); nothing in `engine/chips/` hardcodes GW19/GW20 or chip counts.
- The wildcard never triggers: the flag calls `decide(..., wc_now=None, wc_next=None, sight=None)`.
- Frozen settings are untouched (`backtest/frozen.toml`: horizon 5, decay 0.85, ft_gain 2.0, hit_margin 2.0). Backtest model total stays **6,809** (2239 / 2484 / 2086).
- Wildcard horizon = frozen horizon (5 GWs) and weights `decay ** k`; Free Hit = one week, weight 1.0.
- Budget for any rebuild = bank + sell values; sell value approximated by `now_cost` (as in `recommend`).
- "Far" week = more than 5 GWs after the next deadline GW; shown muted with "rough" copy.
- Unvalidated tag on the wildcard and what-if cards.
- A chip-job failure prints `::warning::chip plan failed: ...`, keeps the previous `latest.json`, and never blocks the decision or the snapshot.
- Files: `<data_root>/chips/<season>/<snapshot_ts>.json` and `<data_root>/chips/latest.json`, schema 1, written atomically (tmp + `os.replace`).
- Job run time target: under 2 minutes on real data.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push. Work on branch `step5-chip-planner`.
- Test command: `PYTHONPATH=. "$USERPROFILE/.venvs/fpl-v2/Scripts/python.exe" -m pytest -q`.

## Plan rulings (where the spec leaves the how open)

- **Baseline "uses `recommend`"**: `recommend` reads files for the next GW only, so the baseline calls the same optimiser `best_transfers` with the same frozen policy, candidates and prices that `recommend` uses, one call per week. Same decisions, no file I/O per week. Week 1 of the baseline must equal `recommend`'s transfers (test in Task 4).
- **Tile best weeks vs calendar**: the tile's "best week left" comes from the flag (decide's valuation: your squad after this week's transfers), the calendar uses the simulated squads. They can differ for far weeks; the tile line says "on your current squad" and the Chips page shows both. The flag itself is the only thing that triggers.
- **What-if after a wildcard in week W**: Bench Boost and Triple Captain in weeks W+1..W+4 (within their window) are valued on the wildcard squad; other weeks keep the baseline values.

## Review Focus

1. **Nothing playable this week but chips held later** (today: GW15, all second-half chips open at GW20). Flag is `None`, tile says no chip this week and lists best weeks from GW20; calendar shows GW15–19 with empty chip cells, not zeros. Test in Task 6 and Task 3.
2. **Every chip used / last GW of the season** (no held chips, or next GW = 38 so horizons truncate). Plan writes with empty `wildcard`, `freehit`, `whatif`; wildcard horizon shrinks to the weeks left; page renders "No chips left this season". Test in Task 5.
3. **A double or blank appears** (a team with 2 or 0 fixtures in a GW, or fixtures with `event` null). Calendar lists the team short names under that GW; unscheduled fixtures are counted in `meta.unscheduled`. Test in Task 3.
4. **Plan file stale or missing** (job failed, or an older snapshot's plan). Chips page shows "Chip plan from {time}; older than the latest data" or "No chip plan yet", never an error card; the Decision tile is unaffected. Test in Task 8.
5. **Baseline goes illegal or broke** (hits, price drift, a player leaves the game so `now_cost` missing). Every simulated week stays 15 players, 2/5/5/3, ≤3 per club, bank ≥ 0; missing players are valued at 0 xPts and can still be sold at their last known price. Test in Task 4.

---

### Task 1: Chip windows from the API

**Files:**
- Create: `engine/chips/__init__.py`, `engine/chips/windows.py`
- Test: `tests/test_chips_windows.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) Window(chip: str, start: int, stop: int, used_gw: int | None)`
  - `windows(chips: pd.DataFrame, my_chips: pd.DataFrame) -> list[Window]` — one per API row, sorted by (start, chip); `used_gw` = the `my_chips` event inside [start, stop], else None.
  - `class ApiChips` with `__init__(self, wins: list[Window], played: dict[int, str] | None = None)`, `available(gw) -> list[str]` (chips whose window contains gw, unused, and gw not in `played`; order `engine.sim.chips.CHIPS`), `expiry(chip, gw, last_gw=38) -> int` (stop of the window containing gw, else of the next unused window), `held(gw) -> list[Window]` (unused windows with stop ≥ gw). Duck-types `ChipState` for `decide`.

- [ ] **Step 1: Write the failing tests**

```python
API = pd.DataFrame({"name": ["wildcard","wildcard","freehit","freehit","bboost","bboost","3xc","3xc"],
                    "start_event": [2,20,2,20,1,20,1,20], "stop_event": [19,38,19,38,19,38,19,38]})
USED = pd.DataFrame({"name": ["3xc","freehit","wildcard","bboost"], "event": [3,9,13,14]})

def test_windows_mark_first_half_used():
    w = windows(API, USED)
    assert len(w) == 8
    assert {x.chip for x in w if x.used_gw} == {"3xc","freehit","wildcard","bboost"}
    assert all(x.start == 20 for x in w if x.used_gw is None)

def test_nothing_available_before_second_set_opens():
    c = ApiChips(windows(API, USED))
    assert c.available(15) == []
    assert [x.chip for x in c.held(15)] == ["wildcard","freehit","bboost","3xc"]
    assert c.expiry("bboost", 15) == 38
    assert c.available(20) == ["wildcard","freehit","bboost","3xc"]

def test_made_up_season_follows_api():   # one set, Triple Captain only GW10-30
    api = pd.DataFrame({"name": ["3xc"], "start_event": [10], "stop_event": [30]})
    c = ApiChips(windows(api, USED.iloc[:0]))
    assert c.available(9) == [] and c.available(10) == ["3xc"] and c.expiry("3xc", 12) == 30

def test_one_chip_per_gw():
    c = ApiChips(windows(API, USED), played={21: "bboost"})
    assert c.available(21) == []
```

- [ ] **Step 2:** Run `pytest tests/test_chips_windows.py -q`. Expected: FAIL (module not found).
- [ ] **Step 3:** Implement `engine/chips/windows.py` with the interfaces above.
- [ ] **Step 4:** Run the file; Expected: 4 passed. Full suite green.
- [ ] **Step 5:** Commit "Step 5: chip windows read from the API".

### Task 2: Live inputs shared by recommend and the planner

**Files:**
- Modify: `engine/live.py`
- Test: `tests/test_live.py`

**Interfaces:**
- Produces:
  - `@dataclass LiveInputs(gw, season, rules, players, roster, cands, pos: dict, team: dict, prices: dict, squad: list, bank: int, ft: int, notes: list, view, avail: dict)` — `cands` has `element, position, team, cost`.
  - `load_inputs(data_root: Path, now) -> LiveInputs` — everything `recommend` reads today, unchanged logic.
  - `project_gws(inp: LiveInputs, cfg: ModelConfig, gws: list[int]) -> pd.DataFrame` — the existing `project(view, gws, cfg.with_(availability="given"), availability=inp.avail)` plus `web_name`.
  - `recommend(...)` keeps its signature and output; it now calls the two functions above.

- [ ] **Step 1:** Write `test_recommend_unchanged_by_refactor(root)`: compute `recommend` at `NOW=2026-12-12 12:00Z`, assert gw == 15, and its `squad, outs, ins, captain, round(gain, 3)` equal the values captured by running the current code once before the refactor (record them into the test as literals). Write `test_project_gws_to_38(root)`: `project_gws(load_inputs(root, NOW), cfg, list(range(15, 39)))` has 24 GW columns after pivot and every xpts in [0, 30].
- [ ] **Step 2:** Run; Expected: FAIL (`load_inputs` not defined) — the first test passes before the refactor by construction; record that it passed on old code.
- [ ] **Step 3:** Refactor `engine/live.py` as specified; no behaviour change.
- [ ] **Step 4:** Run `tests/test_live.py tests/test_decide.py tests/test_decision.py`; Expected: all pass.
- [ ] **Step 5:** Commit "Step 5: live inputs shared by recommend and the chip planner".

### Task 3: Calendar maths (pure)

**Files:**
- Create: `engine/chips/calendar.py`
- Test: `tests/test_chips_calendar.py`

**Interfaces:**
- Consumes: `engine.store.tables.team_fixture_counts(fixtures)`.
- Produces:
  - `doubles_blanks(fixtures: pd.DataFrame, teams: pd.DataFrame, gws: list[int]) -> dict[int, dict]` → `{gw: {"doubles": [short...], "blanks": [short...]}}` (short names sorted); a team with no row for a GW is a blank.
  - `unscheduled(fixtures) -> int` (fixtures with null `event`).
  - `element_fixture_counts(fixtures, roster, gws) -> pd.DataFrame` (element × gw counts; the `n_fix` argument of `decide`).
  - `top_weeks(values: dict[int, float | None], n: int = 3) -> dict[int, int]` → `{gw: rank}` for the n highest non-None values > 0 (ties: earlier GW first).
  - `clashes(best: dict[str, int]) -> set[int]` → GWs that are the #1 week of 2+ chips.

- [ ] **Step 1: Write the failing tests**

```python
def test_double_and_blank_named():
    fx = pd.DataFrame({"event": [20, 20, 20, None], "team_h": [1, 1, 3, 2], "team_a": [2, 3, 4, 4]})
    teams = pd.DataFrame({"id": [1,2,3,4,5], "short_name": ["ARS","AVL","BOU","BRE","BHA"]})
    db = doubles_blanks(fx, teams, [20])
    assert db[20]["doubles"] == ["ARS", "BOU"] and db[20]["blanks"] == ["BHA"]
    assert unscheduled(fx) == 1

def test_top_weeks_skip_none_and_nonpositive():
    assert top_weeks({20: 3.0, 21: None, 22: 5.0, 23: -1.0, 24: 3.0}) == {22: 1, 20: 2, 24: 3}

def test_clash_when_two_chips_share_best_week():
    assert clashes({"bboost": 26, "3xc": 26, "freehit": 31}) == {26}
```

- [ ] **Step 2:** Run; Expected: FAIL (module not found).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run; Expected: 3 passed.
- [ ] **Step 5:** Commit "Step 5: calendar maths (doubles, blanks, top weeks, clashes)".

### Task 4: The baseline — simulated transfers to GW38

**Files:**
- Create: `engine/chips/baseline.py`
- Test: `tests/test_chips_baseline.py`

**Interfaces:**
- Consumes: `engine.opt.milp.best_transfers`, `TransferPolicy`; `engine.sim.squad.roll_free_transfers`; `LiveInputs` fields `cands, prices, squad, bank, ft, rules, pos, team` (Task 2).
- Produces:
  - `@dataclass Week(gw: int, before: list, after: list, bank_before: int, bank_after: int, ft: int, outs: list, ins: list, hits: int)`
  - `simulate_plan(cands: pd.DataFrame, X_long: pd.DataFrame, squad: list, bank: int, ft: int, prices: dict, rules, policy: TransferPolicy, last_gw: int = 38) -> list[Week]` — for each g from `X_long.columns[0]` to `last_gw`: `best_transfers` on `X_long[g : g+horizon-1]` with sell values = `prices` (missing → last known, else 0); apply; `hits = max(0, len(ins) - ft)`; next `ft = roll_free_transfers(max(ft - len(ins), 0), rules, g + 1)`; bank updated by price flow.

- [ ] **Step 1:** Write tests on a synthetic 60-player market (4 positions, 20 clubs, prices 40–120, xPts fixed per player per GW with a player who turns from 2 to 9 xPts at GW23):
  - `test_baseline_banks_free_transfers`: when no move clears `ft_gain`, `ft` goes 1,2,3,4,5,5 (cap = `rules.max_free_transfers`).
  - `test_baseline_squads_stay_legal`: every `Week.after` passes `engine.sim.squad.validate_squad` and `bank_after >= 0`.
  - `test_baseline_buys_the_riser`: the GW23 riser is bought in a week ≤ 23.
  - `test_baseline_survives_missing_price`: a squad player absent from `prices` and from X is sold at 0 / valued 0 xPts; every week still legal.
  - `test_first_week_matches_recommend(root)` (real data, skip without it): `simulate_plan(...)[0]` outs/ins equal `recommend(...)`'s.
- [ ] **Step 2:** Run; Expected: FAIL (module not found).
- [ ] **Step 3:** Implement `simulate_plan`.
- [ ] **Step 4:** Run; Expected: 5 passed. Print the real-data run time in the test output (`-s`): ~24 weeks × ~0.4 s.
- [ ] **Step 5:** Commit "Step 5: simulated transfer plan to GW38 (the baseline)".

### Task 5: Chip values, wildcard, Free Hit and what-if

**Files:**
- Create: `engine/chips/planner.py`
- Test: `tests/test_chips_planner.py`

**Interfaces:**
- Consumes: `Window, ApiChips` (Task 1); `doubles_blanks, unscheduled, top_weeks, clashes` (Task 3); `Week, simulate_plan` (Task 4); `engine.opt.chips.Market, lineup_value, squad_value`; `engine.opt.milp.pick_lineup`.
- Produces:
  - `chip_values(weeks: list[Week], X_long, market_for: Callable[[Week], Market], held: list[Window], horizon: int, decay: float) -> tuple[dict[str, dict[int, float]], dict[int, list], dict[int, list]]` → `(values, wc_squads, fh_squads)`; `values` per chip, per GW in its window (≥ next GW): `3xc` = captain xPts of `Week.after`; `bboost` = bench xPts of `Week.after`; `freehit` = `market.rebuild(X[[g]], [1.0])` value − `lineup_value(Week.before, X[g])`; `wildcard` = rebuild over `X[g : g+horizon-1]` with `decay**k` weights − (`squad_value(Week.after, ...)` − 4 × hits). `wc_squads` / `fh_squads` are the rebuilt squads by GW.
  - `whatif(values, wc_squads, X_long, pos, held) -> dict[str, dict[int, dict]]` → `{chip: {gw: {"value": v, "others": {other: {"before": [gw, v], "after": [gw, v] | None}}}}}`. "After" excludes gw; after a wildcard, `bboost`/`3xc` in gw+1..gw+4 are revalued on `wc_squads[gw]`.
  - `build_plan(inp: LiveInputs, X_long, fixtures, teams, my_chips, chips, policy, model_version: str, snapshot_ts: str, now) -> dict` — the schema-1 plan below. Projections from `project_gws` (Task 2) are passed in as `X_long`.
- Plan schema (field names are fixed; the app reads them):

```text
{schema: 1,
 meta: {season, gw, snapshot_ts, created_at, model_version, run_seconds, unscheduled, far_after},
 chips: [{chip, name, window: [start, stop], used_gw | null}],
 weeks: [{gw, far, doubles: [..], blanks: [..], values: {chip: float | null}, top: {chip: rank}, clash}],
 wildcard: {gw, gain, gain_next, cost_of_waiting, ins: [P], outs: [P], squad: [P], bb_after: [[gw, v]]} | null,
 freehit: [{gw, gain, squad: [P], xi: [id], captain: id}]   (top 3 weeks; [] if not held),
 whatif: {chip: {"<gw>": {value, others: {chip: {before: [gw, v], after: [gw, v] | null}}}}},
 baseline: [{gw, outs: [id], ins: [id], hits}]}
P = {id, name, pos, team, price, xpts}   (xpts summed over the wildcard horizon / the FH week)
```

  `cost_of_waiting = gain − gain_next` (wildcard in its first playable week vs one week later); `far = gw > meta.gw + 5`; `far_after = meta.gw + 5`.

- [ ] **Step 1:** Write tests on the Task 4 synthetic market:
  - `test_freehit_and_wildcard_squads_legal`: every squad in `fh_squads` / `wc_squads` passes `validate_squad` and costs ≤ budget.
  - `test_bboost_best_in_double_week`: whole squad doubled in GW26 → `top_weeks(values["bboost"])[26] == 1`.
  - `test_whatif_blocks_chosen_week`: with BB best at GW26, `whatif(...)["3xc"][26]["others"]["bboost"]["after"][0] != 26`.
  - `test_whatif_wildcard_revalues_bboost`: a wildcard squad with a stronger bench raises `after` BB value in gw+1..gw+4 over `before`.
  - `test_values_none_outside_window`: next GW 15, windows from 20 → `weeks` for GW15–19 have every chip value None (shown empty, not 0).
  - `test_no_chips_left_plan_is_empty`: all windows used → `wildcard is None`, `freehit == []`, `whatif == {}`, every `values` cell None.
  - `test_last_gw_truncates_wildcard_horizon`: next GW 37 → the wildcard uses 2 weeks, no exception.
- [ ] **Step 2:** Run; Expected: FAIL (module not found).
- [ ] **Step 3:** Implement `chip_values`, `whatif`, `build_plan`.
- [ ] **Step 4:** Run; Expected: 7 passed. Full suite green.
- [ ] **Step 5:** Commit "Step 5: chip values, wildcard and Free Hit planners, what-if".

### Task 6: The flag and the Decision tile

**Files:**
- Modify: `engine/chips/planner.py` (add flag), `engine/decision.py` (`chip_state` → `chip_tile`), `jobs/decide.py`, `app/templates/decision.html.j2` (chip tile), `app/static/floodlight.css`
- Test: `tests/test_chips_planner.py`, `tests/test_decision.py`, `tests/test_render.py`

**Interfaces:**
- Produces:
  - `@dataclass ChipFlag(chip: str | None, gain: float | None, best: dict[str, tuple[int, float]])`
  - `chip_flag(inp: LiveInputs, rec: LiveRecommendation, X_long, n_fix, api: ApiChips) -> ChipFlag` — calls `decide(rec.gw, api, 38, rec.squad, Market(inp.cands, inp.squad, sv, inp.bank, inp.rules, inp.pos), X_long, n_fix, None, None, sight=None)`; `best` = for each held FH/BB/TC, its best week and value from gw to expiry with decide's valuation (TC/BB on `rec.squad`, FH vs `inp.squad`).
  - `chip_tile(flag: ChipFlag | None, my_chips, chips, gw) -> dict` with keys `state` (`"play"`, `"not_advised"`, `"none_left"`), `text`, `best: [{chip, name, gw, value}]`. Copy (exact):
    - play: `"Play {Name} this week: {+gain:.1f} pts projected. Best week left for it."`
    - not_advised: `"None advised this week."`, with `best` listing each held FH/BB/TC as `"{Name}: GW{gw} ({value:+.1f}) on your current squad"`.
    - none_left: unchanged Step 3 text.
    - `flag is None` (flag failed): the Step 3 not_advised text without the Step 5 sentence.
  - `build_decision(..., chip_flag: ChipFlag | None = None)`; payload `chip` = `chip_tile(...)`. `SCHEMA_VERSION` stays 2 (new keys only).
  - `make_decision` computes the flag after `recommend` via `load_inputs`, `project_gws(gw..38)`, `element_fixture_counts`, `ApiChips(windows(...))`; a failure prints `::warning::chip flag failed: ...` and passes `None`.
- Template: tile shows `text`, then the `best` lines (small, muted), then a link `Chip planner →` to `?page=chips` (`target="_self"`).

- [ ] **Step 1:** Write tests:
  - `test_flag_matches_decide`: synthetic inputs with a whole-squad double in the current GW and BB available → `chip_flag(...).chip == decide(...).chip == "bboost"`; with BB unavailable → both None.
  - `test_flag_none_before_window(real)`: GW15 real data → `chip is None` and `best` has keys `freehit, bboost, 3xc` all with gw ≥ 20; no `wildcard` key.
  - `test_chip_tile_play_copy`: `chip_tile(ChipFlag("bboost", 8.06, {}), ...)["text"] == "Play Bench Boost this week: +8.1 pts projected. Best week left for it."`
  - Update `test_chip_state` → `test_chip_tile_states` (none_left keeps "GW20"; not_advised lists best weeks; `None` flag has no "Step 5" text).
  - `test_render_chip_tile_links_to_planner`: rendered HTML contains `href="?page=chips"` and the best lines.
- [ ] **Step 2:** Run; Expected: FAIL (`chip_flag` / `chip_tile` not defined).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the three test files; Expected: pass. Full suite green; `make_decision` on real data still under 5 s.
- [ ] **Step 5:** Commit "Step 5: chip flag on the Decision Screen".

### Task 7: The chip plan job

**Files:**
- Create: `jobs/chips.py`
- Modify: `jobs/tick.py` (`after_snapshot`)
- Test: `tests/test_chips_job.py`, `tests/test_decide.py`

**Interfaces:**
- Consumes: `build_plan` (Task 5), `load_inputs`, `project_gws` (Task 2), `load_frozen`, `model_version`.
- Produces: `write_plan(root: Path, now, log=print) -> Path`; `main()` for `python -m jobs.chips`. `after_snapshot` runs it in its own try-block after the decision (warning `::warning::chip plan failed: {type}: {msg}`), before predict/score.

- [ ] **Step 1:** Write tests:
  - `test_write_plan_files(root)`: real data at `NOW` → `chips/<season>/<ts>.json` and `chips/latest.json` exist, equal, `schema == 1`, `meta.gw == 15`, weeks cover GW15–38, every chip in `chips` has `window[0] >= 20` or a `used_gw`.
  - `test_after_snapshot_chip_failure_keeps_old_plan(root, monkeypatch, capsys)`: pre-write a `latest.json`, monkeypatch `build_plan` to raise → decision still written, old `latest.json` unchanged, warning printed.
- [ ] **Step 2:** Run; Expected: FAIL (module not found).
- [ ] **Step 3:** Implement; record `meta.run_seconds`.
- [ ] **Step 4:** Run; Expected: pass; print run time (target < 120 s).
- [ ] **Step 5:** Commit "Step 5: chip plan job after every snapshot".

### Task 8: The Chips page

**Files:**
- Create: `app/templates/chips.html.j2`, `app/chips_view.py` (pure render)
- Modify: `app/streamlit_app.py` (routing by `st.query_params.get("page")`), `app/data.py` (`load_plan`), `app/templates/decision.html.j2` (header nav), `app/static/floodlight.css`
- Test: `tests/test_chips_view.py`, `tests/test_app.py`

**Interfaces:**
- Produces:
  - `load_plan(root: Path) -> tuple[dict | None, str]` → (plan, status) with status `"ok"`, `"stale"` (plan `snapshot_ts` older than the newest snapshot), `"missing"` (no file / unreadable / wrong schema).
  - `render_chips(plan: dict | None, status: str, now) -> str` (sections: your chips; calendar; wildcard; Free Hit) and `render_whatif(plan: dict, chip: str, gw: int) -> str`.
  - Header nav in both templates: `Decision` / `Chips` links (`?page=decision`, `?page=chips`, `target="_self"`), current page highlighted.
  - Streamlit: Chips page = `st.html(render_chips(...))`, then two `st.selectbox` (chip names held; GWs in that chip's window from `plan.whatif`) in a narrow container styled to Floodlight, then `st.html(render_whatif(...))`.
- Copy (exact): status stale → `"Chip plan from {time}; older than the latest data. It refreshes after the next snapshot."`; missing → `"No chip plan yet. It is worked out after the next data refresh."`; no chips held → `"No chips left this season."`; far weeks note → `"Weeks after GW{far_after} are rough: fixtures and form will change."`; Free Hit card note → `"Your squad comes back the week after, so the gain is that week's only."`; wildcard column header tag → `"your call"`.

- [ ] **Step 1:** Write tests:
  - `test_render_chips_sections`: a small hand-made plan → HTML contains the four section titles in order, `your call`, `Unvalidated` twice, a `far` class on weeks > far_after, `DGW` mark listing a double team.
  - `test_render_chips_missing_and_stale`: exact copy above for each status; no exception with `plan=None`.
  - `test_render_whatif_shows_before_after`: contains both GWs and `+` formatted values.
  - `test_load_plan_status(root)`: missing → `"missing"`; file with older `snapshot_ts` → `"stale"`; matching → `"ok"`.
  - `test_app_chips_page_runs(root, monkeypatch)`: Streamlit `AppTest` with `?page=chips` runs without exception (pattern of `test_app_runs`).
- [ ] **Step 2:** Run; Expected: FAIL.
- [ ] **Step 3:** Implement; calendar shading = cell background alpha proportional to value ÷ that chip's max (more = brighter accent); phone (<640 px): calendar scrolls horizontally with the GW column sticky.
- [ ] **Step 4:** Run; Expected: pass. Full suite green.
- [ ] **Step 5:** Commit "Step 5: Chips page".

### Task 9: Backtest case studies

**Files:**
- Modify: `backtest/runner.py` (record `chip_proj` = `call.gains[call.chip]` per GW, NaN otherwise)
- Create: `backtest/chip_cases.py`
- Output: `backtest/results/chip_cases_<date>.md`

**Interfaces:**
- `python -m backtest.chip_cases` runs `model` and the live configuration (`chip_rule="best_week"`, `chip_sight=None`, `chip_set=("freehit","bboost","3xc")`) on 2025-26 and 2026-27, and writes per season: each chip's week, projected gain at the time, actual chip-week points, and the season total vs model. Header says "case studies, not statistics" (brief 6a.5).

- [ ] **Step 1:** Write `test_runner_records_chip_projection` (tests/test_chips_policy.py, existing synthetic harness): a chip week row has finite `chip_proj`, other rows NaN.
- [ ] **Step 2:** Run; Expected: FAIL (no column).
- [ ] **Step 3:** Implement the column and the script.
- [ ] **Step 4:** Run the test; run `python -m backtest.run` model total and confirm **6,809** unchanged; run `python -m backtest.chip_cases`.
- [ ] **Step 5:** Commit "Step 5: chip case studies on the two-set seasons" (include the results file).

### Task 10: Validation on real data (no new code)

- [ ] Run `python -m jobs.chips` on a scratch copy of `data/`; record run time, the GW20–38 calendar's top weeks per chip, the wildcard card (first week, gain, gain next week, cost of waiting) and the top Free Hit week.
- [ ] Start the app on the scratch data (`.claude/launch.json` config with `FPL_DATA_ROOT`), open `?page=chips`, measure load (< 2 s), and take screenshots at 1280 and 375 wide of both pages; check the tile's link.
- [ ] Full suite green; backtest 6,809 unchanged; then the whole-branch review and finishing-a-development-branch.
