# Step 3: Decision Screen v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a Floodlight-styled Streamlit Decision Screen that reads a decision file the refresh bot writes after every snapshot.

**Architecture:** the engine gains a points breakdown and a pure `build_decision` that turns `LiveRecommendation` into a JSON dict. `jobs/decide.py` writes it after each snapshot (and feeds `jobs.predict` the same recommendation). `app/` renders the dict to one HTML page with Jinja2 and shows it via `st.html`, falling back to computing live if the file is missing or stale.

**Tech Stack:** Python 3.12, pandas, scipy (existing); Jinja2 and Streamlit 1.68 (app only).

**Spec:** `docs/specs/2026-12-10-step3-decision-screen-design.md`

## Global Constraints
- `engine/` never imports `backtest/`, `jobs/`, `app/` or streamlit. `app/` may import `engine/` and `jobs/`.
- Prices are integer 0.1m units internally; the payload stores display-ready strings plus raw ints.
- Backtest numbers must not change: `project()` totals stay identical.
- Decision files: `data/decisions/<season>/<snapshot_ts>.json` and `data/decisions/latest.json`, `schema: 1`.
- A decision or prediction failure never blocks a snapshot (warning only, as today).
- Floodlight tokens: ground `#0B1020`, card `#141B2E`, border `#232C45`, accent `#C8F25A`, text `#E8ECF4`, muted `#9BA5BD`, out-red `#FF9B85`; fonts Space Grotesk (headings, numbers) and Inter (text).
- Fixture text: opponent short name, UPPER case at home, lower case away, `"(H)"`/`"(A)"` suffix; a blank is `"BLANK"`; a double joins with `" + "`.
- Streamlit and Jinja2 go only in `app/requirements.txt` (first line `-r ../requirements.txt`).
- Run tests with `PYTHONPATH=. "$USERPROFILE/.venvs/fpl-v2/Scripts/python.exe" -m pytest -q`.

## Review Focus
1. A player who blanks this GW (in XI or bench) → fixture text `BLANK`, his why says "blank GW", nothing crashes. Test in Task 2.
2. A double-GW player → fixture text `"CHE (H) + ars (A)"`, xpts summed. Test in Task 2.
3. Names with accents or HTML characters (Groß, Muharemović, `<b>`) → shown intact and escaped. Test in Task 4.
4. The engine recommends no transfers → hero reads "No transfers. Captain <name>." and the transfers card reads "Save your free transfer: <n> banked next week." Tests in Tasks 2 and 4.
5. `latest.json` corrupt, from another schema, or older than the newest snapshot → the app computes live and shows the "worked out live" tag. Test in Task 5.

---

### Task 1: Projection breakdown

**Files:**
- Modify: `engine/model/project.py` (the points block around lines 255–285)
- Test: `tests/test_model.py`

**Interfaces:**
- Produces: `engine.model.project.PARTS = ("pts_app", "pts_att", "pts_cs", "pts_gc", "pts_saves", "pts_bonus", "pts_cards", "pts_dc")`; `project()` output gains these 8 float columns per (element, gw), summed over fixtures like `xpts`; zero for blanks.

- [ ] **Step 1: Write failing tests** in `tests/test_model.py`:
  - `test_parts_sum_to_xpts`: build the view the existing model tests use, `out = project(view, gws)`; `assert set(PARTS) <= set(out.columns)`; `np.testing.assert_allclose(out[list(PARTS)].sum(axis=1), out["xpts"], atol=1e-9)`.
  - `test_parts_zero_for_blank`: rows with `n_fix == 0` have all parts `== 0`.
  - `test_xpts_unchanged`: hard-code the `xpts` sum for that same view, captured from the current code **before** editing (run it once and paste the number), `assert out["xpts"].sum() == pytest.approx(<captured>, abs=1e-6)`.
- [ ] **Step 2:** run `pytest tests/test_model.py -q`. Expected: the first two FAIL (KeyError / missing columns), the third PASSES.
- [ ] **Step 3:** in `project()`, compute each part as its own array (appearance `2*p60 + 1*clip(pplay-p60)`, attack, clean sheet, goals conceded, saves, bonus, cards, DefCon (0 when off)), set `xpts` = their sum, and aggregate them in the `per_gw` groupby and the `fillna(0.0)`.
- [ ] **Step 4:** run the full suite. Expected: all PASS (131 + 3).
- [ ] **Step 5:** commit `Step 3: points breakdown per projection`.

### Task 2: Decision payload

**Files:**
- Create: `engine/decision.py`
- Test: `tests/test_decision.py`

**Interfaces:**
- Consumes: `engine.live.LiveRecommendation` (fields `gw, projections, squad, outs, ins, hits, gain, xi, bench, captain, vice, free_transfers, bank, notes`); `PARTS` from Task 1.
- Produces:
  - `SCHEMA_VERSION = 1`
  - `fixture_text(team: int, gw: int, fixtures: pd.DataFrame, short: dict[int, str]) -> str`
  - `player_why(row: Mapping) -> str`: row has `xmins, n_fix, avail` and the PARTS
  - `build_alerts(squad: list[int], xi: list[int], players: pd.DataFrame, proj_gw: pd.DataFrame) -> list[dict]`: each `{"level": "ok"|"warn"|"info", "text": str}`
  - `chip_state(my_chips: pd.DataFrame, chips: pd.DataFrame, gw: int) -> dict`: `{"state": "none_left"|"not_advised", "text": str}`
  - `build_decision(rec, players, teams, fixtures, my_chips, chips, *, season: str, snapshot_ts: str, snapshot_kind: str, deadline: str, model_version: str, now: datetime) -> dict` with keys `schema, meta, summary, transfers, captain, vice, xi, bench, near_ties, chip, alerts, notes` as in the spec §2. `summary` has `n_transfers, hits, gain, ft_before, ft_after, bank_after (int), projected_points, headline`. Each player entry has `id, name, pos, team, fixture, xpts, xmins, new, role ("C"|"VC"|""), why`. Each transfer has `out, in` (player entries plus `price` int and `xpts_by_gw` list and `total`), `gain` (in total − out total), `why`.

- [ ] **Step 1: Write failing tests** in `tests/test_decision.py`, using small hand-built DataFrames for the helpers and the real-data `root` fixture pattern from `tests/test_live.py` (copy of `data/`, `now = 2026-12-12 12:00 UTC`) for `build_decision`:
  - `test_fixture_text_home_away_blank_double`: home → `"CHE (H)"`; away → `"ars (A)"`; none → `"BLANK"`; two fixtures → `"CHE (H) + ars (A)"`.
  - `test_player_why_top_three_parts`: parts att 2.6, app 1.9, bonus 0.4, cs 0.1, xmins 88 → `"xMins 88 · goals and assists 2.6 · appearance 1.9 · bonus 0.4"`; blank → contains `"blank GW"`; avail 0.5 → contains `"50% chance of playing"`.
  - `test_alerts_thresholds`: status `d` with news → warn containing the news; XI xmins 55 → warn containing "rotation"; likelihood −3 → "very likely to fall"; −2 → "likely to fall"; +2 → "likely to rise" (info); a clean squad → exactly `[{"level": "ok", "text": "No injuries or doubts in your squad."}]`.
  - `test_chip_state`: all 4 first-half chips used at GW15 → `state == "none_left"` and text mentions `"GW20"`; one left → `"not_advised"`.
  - `test_build_decision_real_gw15`: `len(xi) == 11`, `len(bench) == 4`, bench[0] is a GK, exactly one `role == "C"` and it is in the XI, `summary["bank_after"] >= 0`, every transfer's `in` is in xi+bench, `json.dumps(payload)` works, `meta["gw"] == 15`.
  - `test_build_decision_no_transfers`: the GW15 rec with `outs=ins=[]`, `gain=0` → `summary["headline"] == "No transfers. Captain <captain name>."`; `summary["ft_after"] == min(ft+1, 5)`.
- [ ] **Step 2:** run `pytest tests/test_decision.py -q`. Expected: FAIL (module not found).
- [ ] **Step 3:** implement `engine/decision.py`. Part labels: `appearance, goals and assists, clean sheet, goals conceded, saves, bonus, cards, defensive contributions`; show the top 3 by absolute value at 1 dp. Near ties: consecutive XI/bench choices whose xpts differ by ≤ 0.1, as `["Kinsky / Trafford", ...]`. Headline: `"Make {n} transfer(s). Captain {name}."`. Transfer why: both totals, the per-GW differences, and when the plan has 2+ moves and dropping this one makes the bank negative, `"pays for the other move"`. Captain why: the top 3 XI projections.
- [ ] **Step 4:** run the tests. Expected: PASS.
- [ ] **Step 5:** commit `Step 3: decision payload`.

### Task 3: Write decisions after every snapshot

**Files:**
- Create: `jobs/decide.py`
- Modify: `jobs/predict.py` (`write_predictions` takes an optional `rec`), `jobs/tick.py` (`after_snapshot`)
- Test: `tests/test_decide.py`

**Interfaces:**
- Consumes: `build_decision` (Task 2), `engine.live.recommend`, `backtest.frozen.load_frozen`, `jobs.predict.model_version`.
- Produces:
  - `make_decision(root: Path, now: datetime, rec: LiveRecommendation | None = None) -> dict`
  - `write_decision(root: Path, now: datetime, rec=None, log=print) -> Path`: returns the dated file path; also writes `latest.json`
  - `write_predictions(root, now, log=print, rec=None)`: unchanged when `rec` is None
  - `after_snapshot(kind, root, now)`: for every kind, compute `rec` once and call `write_decision`; for `pre_deadline` also `write_predictions(..., rec=rec)`; for `post_gw` still `score_predictions`. Each call has its own try/except with a `::warning::` print.

- [ ] **Step 1: Write failing tests** with the `root` fixture:
  - `test_write_decision_files`: both files exist, are identical, `json.loads(...)["schema"] == 1`, the dated name is `<last manifest ts>.json` under `decisions/2026-27/`.
  - `test_screen_matches_log`: `rec = recommend(...)`; `write_decision(root, now, rec)`; `write_predictions(root, now, rec=rec)`; the logged captain id == payload captain id, and the logged transfer (out, in) pairs == the payload's.
  - `test_after_snapshot_daily_writes_decision`: `after_snapshot("daily", root, now)` creates `latest.json` and no `predictions_log` rows.
  - `test_after_snapshot_survives_failure`: monkeypatch `jobs.decide.recommend` to raise → no exception, and output contains `::warning::`.
- [ ] **Step 2:** run them. Expected: FAIL (module not found).
- [ ] **Step 3:** implement. Write JSON with `indent=1, ensure_ascii=False` via a temp file then `os.replace`.
- [ ] **Step 4:** run the full suite. Expected: PASS.
- [ ] **Step 5:** commit `Step 3: decision file after every snapshot`.

### Task 4: Floodlight renderer

**Files:**
- Create: `app/__init__.py`, `app/render.py`, `app/templates/decision.html.j2`, `app/static/floodlight.css`, `app/requirements.txt` (`-r ../requirements.txt`, `streamlit>=1.68`, `jinja2>=3.1`)
- Test: `tests/test_render.py` (`pytest.importorskip("jinja2")`)

**Interfaces:**
- Consumes: the payload dict (Task 2), `engine.freshness.status(...)` dict.
- Produces: `render(payload: dict, freshness: dict, now: datetime, live_computed: bool = False) -> str`, a full HTML fragment (`<link>` fonts + `<style>` + body markup), and `countdown(deadline_iso: str, now: datetime) -> str` (`"1d 22h 30m"`, `"45m"`, or `"passed"`).

- [ ] **Step 1: Install app deps** into the venv: `"$USERPROFILE/.venvs/fpl-v2/Scripts/python.exe" -m pip install -r app/requirements.txt`.
- [ ] **Step 2: Write failing tests** using the payload from `make_decision` on the `root` fixture (saved once to `tests/golden/decision_gw15.json` so render tests don't run the engine):
  - `test_countdown`: deadline 2026-12-12T13:30Z, now 2026-12-10T15:00Z → `"1d 22h 30m"`; now after → `"passed"`.
  - `test_render_contains_core_blocks`: output contains the headline, `"1d 22h 30m"`, each XI name, `"Bench, in order"`, `"<details"` at least once per transfer, and no `"{{"` or `"{%"`.
  - `test_render_escapes_names`: payload with an XI name `"<b>x</b>"` → contains `"&lt;b&gt;x&lt;/b&gt;"` and not `"<b>x</b>"`; `"Groß"` and `"Muharemović"` appear verbatim.
  - `test_render_no_transfers`: the no-transfer payload → contains `"No transfers. Captain"` and `"Save your free transfer"`.
  - `test_render_states`: `freshness["age_hours"] = 30` → contains `"Data is 30h old"`; `now` after the deadline → contains `"deadline passed"`; `live_computed=True` → contains `"worked out live"`.
- [ ] **Step 3:** run them. Expected: FAIL.
- [ ] **Step 4:** implement `render` with `jinja2.Environment(autoescape=True)` loading the template, the CSS inlined into a `<style>` tag. Port the markup from the mockup's `Main.dc.html` artboard (canvas `https://claude.ai/artifact/2Gasoyo9Ydsmwn3SWjBbEW`): header, hero + four tiles, transfer cards with `<details><summary>Why</summary>`, captain/vice cards with the Step 4 note, pitch with bench grid and near ties, alerts with ok/warn/info dot colours `#6EE7A8`/`#FFB35C`/`#7FB2FF`. Under transfers: "Based on your squad at the GW{gw-1} deadline. Already made these? You're done." Media queries: two columns ≥ 900px; below 600px, hide the pitch and show the XI list from the `Phone.dc.html` artboard.
- [ ] **Step 5:** run the tests. Expected: PASS.
- [ ] **Step 6:** commit `Step 3: Floodlight renderer`.

### Task 5: The Streamlit app

**Files:**
- Create: `app/data.py`, `app/streamlit_app.py`, `.streamlit/config.toml` (`[theme] base="dark"`, `backgroundColor="#0B1020"`; `[client] toolbarMode="minimal"`)
- Test: `tests/test_app.py` (`pytest.importorskip("streamlit")`)

**Interfaces:**
- Consumes: `render`, `make_decision`, `engine.freshness.status`, `engine.store.snapshots.read_manifest` / `latest_table`.
- Produces: `load_decision(root: Path, now: datetime) -> tuple[dict, bool]` (payload, live_computed). It uses `latest.json` when it parses, `schema == 1` and `meta.snapshot_ts` equals the newest manifest ts; otherwise `make_decision(root, now)` and `True`.

- [ ] **Step 1: Write failing tests:**
  - `test_load_decision_prefers_file`: after `write_decision`, `load_decision` returns `live_computed is False`.
  - `test_load_decision_fallbacks` (parametrised): `latest.json` missing / `"{not json"` / `schema: 0` / `snapshot_ts` older than the manifest → `live_computed is True` and a valid payload.
  - `test_app_runs`: `AppTest.from_file("app/streamlit_app.py")` with env `FPL_DATA_ROOT` set to the fixture root, `.run(timeout=60)`, `not at.exception`.
- [ ] **Step 2:** run them. Expected: FAIL.
- [ ] **Step 3:** implement `streamlit_app.py`: `st.set_page_config(page_title="FPL v2 · Decision", layout="wide", initial_sidebar_state="collapsed")`; inject CSS hiding `header`, `footer`, `#MainMenu` and zeroing block padding; data root from `FPL_DATA_ROOT` else `config.toml`'s `data_root`; `load_decision` wrapped in `st.cache_data` keyed by the newest manifest ts; `st.html(render(...))`. Any exception → `st.html` an error card with the message.
- [ ] **Step 4:** run the full suite. Expected: PASS.
- [ ] **Step 5:** commit `Step 3: Streamlit app`.

### Task 6: Real-data acceptance

**Files:**
- Modify: `README.md` (a "Decision Screen" section: run locally, deploy on Streamlit Community Cloud with main file `app/streamlit_app.py`)

- [ ] **Step 1:** run `python -m jobs.decide` (add a `main()` that writes the decision for now) on the real data, then `streamlit run app/streamlit_app.py`. Screenshot at 1280px and 390px wide in the browser pane, next to the mockup.
- [ ] **Step 2:** time a cold load: `time` from process start to first render < 2 s for the file path (measure `load_decision` + `render`).
- [ ] **Step 3:** full suite passes; commit `Step 3: README and acceptance`; show the user the screenshots, timing and test count; confirm after the next bot snapshot that `data/decisions/latest.json` was committed by the workflow.
