# Transfers Already Made Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the user list transfers already made in `overrides.toml`, so the advice, pages
and log start from the new team before FPL's public data shows it.

**Architecture:** `engine/overrides.py` reads `[[transfer]]` entries and resolves names.
A new `engine/made.py` applies them to the squad, bank and free transfers, checking each one
like a real transfer. `engine/live.load_inputs` applies them, so the recommendation, chip
plan and pages all start from the new team. The decision payload, Decision page and
predictions log carry the moves already made.

**Tech Stack:** Python 3.12, pandas, tomllib, Jinja2 templates, pytest.

**Spec:** `docs/specs/2026-12-15-pending-transfers-design.md`

## Global Constraints

- Entry keys: `gw`, `out`, `in`, optional `in_team`. Keys are case-insensitive, and curly quotes are fixed (reuse `_parse`, `_plain`).
- An entry is applied only when `gw == next_gw`. If `gw < next_gw` it is ignored silently; if `gw > next_gw` it is ignored with a problem.
- Entries apply in file order. A failing entry is skipped with a problem, and later entries still apply.
- Checks: `out` in the current squad; `in` not in it; same `element_type`; at most `rules.max_per_club` (3) per club; bank ≥ 0.
- Prices: sale and purchase at `now_cost` (as `load_inputs` already approximates sale prices).
- Each move uses one free transfer: `ft_left = max(ft - n, 0)`, `made_hits = max(n - ft, 0)`, 4 points each.
- Headline with moves made: `"You've made {m} transfer(s). Make no more. Captain X."`, or `"You've made {m} transfer(s). Make {n} more. Captain X."`.
- Problem texts start with `"Overrides file: "` on the Decision page (the existing alert prefix).
- Nothing can stop a run: a bad entry or file never raises.
- The frozen settings hash, replay totals and the GW15 advice without entries must stay unchanged.

## Review Focus

1. **A file with only player entries, or none:** must behave exactly as today. Test in Task 1 (player-only file) and Task 3 (no file: same squad, bank, ft).
2. **A `[[transfer]]` block inside a file that also has `[[player]]` blocks:** today any other top-level key makes the whole file ignored. Test in Task 1.
3. **The same player in and then out again** (buy A, later sell A for B): a chain must work. Test in Task 2.
4. **`out` names a player shared by two clubs** (two players called Gomez): matched among the squad, with no `out_team` key. Test in Task 2.
5. **A rework between the pre-deadline run and the deadline:** the logged advice must carry the moves made, so it is scored on the right team. Test in Task 4.

---

### Task 1: Read `[[transfer]]` entries

**Files:**
- Modify: `engine/overrides.py`
- Modify: `overrides.toml` (add a commented example)
- Test: `tests/test_overrides.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class MadeEntry: out_ids: tuple[int, ...]; out_name: str; in_id: int; in_name: str` (`out_ids` = every player with that name; Task 2 picks the one in the squad)
  - `load_transfers(path: Path, players: pd.DataFrame, teams: pd.DataFrame, next_gw: int) -> tuple[list[MadeEntry], list[str]]`. Never raises; returns `([], [])` for a missing file.
  - `_load` accepts a top-level `transfer` key next to `player`.

- [ ] **Step 1: Write the failing tests** in `tests/test_overrides.py` (reuse the `tables` fixture; add a `read_tr` fixture like `read` that calls `load_transfers`):

```python
TR = '[[transfer]]\ngw = 15\nout = "Isak"\nin = "Barry"\n'

def test_reads_a_transfer(read_tr):
    got, problems = read_tr(TR)
    assert problems == [] and got == [MadeEntry((379,), "Isak", 249, "Barry")]

def test_transfer_block_keeps_player_entries(read):
    got, problems = read(SAKA + TR)
    assert problems == [] and [o.name for o in got] == ["Saka"]

def test_transfer_expiry_and_future(read_tr):
    assert read_tr(TR.replace("15", "14")) == ([], [])
    got, problems = read_tr(TR.replace("15", "16"))
    assert got == [] and "GW16" in problems[0]

def test_transfer_in_needs_team_when_shared(read_tr):
    body = '[[transfer]]\ngw = 15\nout = "Isak"\nin = "{}"\n'
    got, problems = read_tr(body.format("Gomez"))
    assert got == [] and "in_team" in problems[0]
    got, _ = read_tr(body.format("Gomez") + 'in_team = "BHA"\n')
    assert got[0].in_id == 127

def test_transfer_out_keeps_every_namesake(read_tr):
    got, _ = read_tr('[[transfer]]\ngw = 15\nout = "Gomez"\nin = "Gibbs-White"\n')
    assert set(got[0].out_ids) == {127, 359}

@pytest.mark.parametrize("body", ['gw = 15\nin = "Barry"\n', 'gw = 15\nout = "Isak"\n',
                                  'out = "Isak"\nin = "Barry"\n', TR[13:] + 'plays = 5\n',
                                  'gw = 15\nout = "Nobody"\nin = "Barry"\n'])
def test_bad_transfer_entries(read_tr, body):
    got, problems = read_tr("[[transfer]]\n" + body)
    assert got == [] and len(problems) == 1
```

- [ ] **Step 2: Run them** — `pytest tests/test_overrides.py -q`. Expected: FAIL (`MadeEntry`/`load_transfers` not defined; the mixed file is ignored).
- [ ] **Step 3: Implement.** Factor the name index out of `_load` into `_names(players, teams)` and reuse it. Problems read like `"transfer Isak → Barry: ..."`, matching the tone of player problems. Add a commented `[[transfer]]` example to `overrides.toml`, with one line saying it's only for moves already made for the next deadline.
- [ ] **Step 4: Run** `pytest tests/test_overrides.py -q`. Expected: PASS, including `test_repo_file_loads_and_its_example_works`.
- [ ] **Step 5: Commit** — `git commit -m "Overrides: read transfers already made"`

### Task 2: Apply moves to squad, bank and free transfers

**Files:**
- Create: `engine/made.py`
- Test: `tests/test_made.py`

**Interfaces:**
- Consumes: `MadeEntry` (Task 1); `SeasonRules.max_per_club`.
- Produces:
  - `@dataclass class Made: squad: list[int]; bank: int; ft: int; hits: int; moves: list[tuple[int, int]]; problems: list[str]`
  - `apply_made(squad: list[int], bank: int, ft: int, entries: list[MadeEntry], players: pd.DataFrame, rules) -> Made`. `players` has `id`, `element_type`, `team`, `now_cost`, `web_name`. The `in` player takes the `out` player's place in the list, so squad order (the bench) is kept.

- [ ] **Step 1: Write the failing tests** with a small `players` frame of your own: 15 ids, 2/5/5/3 positions, prices in tenths.
  - `test_valid_move`: squad, bank (`bank + price_out - price_in`), `ft - 1`, `hits == 0`, `moves == [(o, i)]`.
  - `test_chain`: A→B, then B→C ends with C in the squad and 2 moves.
  - `test_namesake_out_matched_in_squad`: `out_ids=(99, o)` with only `o` owned → applied.
  - `test_rejections`: one case each (out not owned; in already owned; other position; a 4th player from one club; bank below zero) → squad unchanged, one problem naming the rule, and the next entry still applied.
  - `test_hits`: `ft = 1`, two valid moves → `ft == 0`, `hits == 1`.
  - `test_no_entries`: inputs returned unchanged, with no problems.
- [ ] **Step 2: Run** `pytest tests/test_made.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement `apply_made`.** Problem wording, for example: `"transfer Isak → Barry skipped: Isak isn't in your squad."`
- [ ] **Step 4: Run** `pytest tests/test_made.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "Apply transfers already made"`

### Task 3: Start the advice from the new team

**Files:**
- Modify: `engine/live.py`
- Test: `tests/test_overrides.py` (uses its `root` fixture)

**Interfaces:**
- Consumes: `load_transfers` (Task 1), `apply_made` (Task 2).
- Produces: `LiveInputs.made: list[tuple[int, int]]` and `LiveInputs.made_hits: int` (both default empty/0). `squad`, `bank` and `ft` are after the moves, and their problems are added to `override_problems`. `LiveRecommendation.made` and `LiveRecommendation.made_hits` are copied from the inputs.

- [ ] **Step 1: Write the failing tests:**

```python
GW15 = ('[[transfer]]\ngw = 15\nout = "Gomez"\nin = "Gibbs-White"\n'
        '[[transfer]]\ngw = 15\nout = "Isak"\nin = "Barry"\n')

def test_no_file_changes_nothing(root):
    inp = load_inputs(root, NOW)
    assert inp.made == [] and 127 in inp.squad and 379 in inp.squad

def test_made_moves_start_the_advice(root):
    before = load_inputs(root, NOW)
    overrides_path(root).write_text(GW15, encoding="utf-8")
    inp = load_inputs(root, NOW)
    assert inp.made == [(127, 480), (379, 249)] and {480, 249} <= set(inp.squad)
    assert inp.ft == max(before.ft - 2, 0) and inp.override_problems == []
    cfg, pol, _ = load_frozen()
    rec = recommend(root, NOW, cfg, pol, inp=inp)
    assert rec.made == inp.made and rec.outs == [] and rec.captain == 411
```

- [ ] **Step 2: Run** `pytest tests/test_overrides.py -q -k "made or no_file"`. Expected: FAIL (`made` not an attribute).
- [ ] **Step 3: Implement** in `load_inputs`, right after the overrides are loaded and before `avail`. Remove the "sell prices approximated" note duplication only if it appears twice; otherwise leave the notes alone.
- [ ] **Step 4: Run** `pytest tests/test_overrides.py tests/test_live.py -q`. Expected: PASS (`test_recommend_unchanged_by_refactor` included).
- [ ] **Step 5: Commit** — `git commit -m "Advice starts from transfers already made"`

### Task 4: Show and log the moves made

**Files:**
- Modify: `engine/decision.py`, `app/render.py`, `app/templates/decision.html.j2`, `jobs/predict.py`, `engine/pages/track.py`
- Test: `tests/test_decision.py`, `tests/test_render.py`, `tests/test_live.py`, `tests/test_pages_track.py`

**Interfaces:**
- Consumes: `rec.made`, `rec.made_hits` (Task 3).
- Produces:
  - Payload `"made": [{"out": entry(o), "in": entry(i)}, ...]`.
  - `summary.made` = m, `summary.made_hits` = k. `summary.ft_before` stays the free transfers left after the moves made.
  - The squad row's `payload_json` in `predictions_log` gains `"made": [[o, i], ...]` and `"made_hits": k`.
  - `advice_points` also subtracts `4 * made_hits`.

- [ ] **Step 1: Write the failing tests:**
  - `test_decision.py::test_headline_with_moves_made`: build a decision from a stub rec with `made=[(127, 480)]`, `outs=[]` → headline `"You've made 1 transfer. Make no more. Captain …"`, `payload["made"][0]["in"]["name"] == "Gibbs-White"`; with one further move → `"Make 1 more."`; with `made=[]` → the headline is unchanged from today.
  - `test_render.py::test_decision_page_shows_moves_made`: the rendered page contains `"Already made"` and both names; without moves, it doesn't contain `"Already made"`.
  - `test_live.py::test_predictions_log_moves_made`: write the GW15 file from Task 3, run `write_predictions`, and the squad row's payload has `made == [[127, 480], [379, 249]]` and `made_hits == 0`.
  - `test_pages_track.py::test_advice_points_counts_hits_already_taken`: the squad payload has `made_hits: 1` → score is 4 lower.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** On the Decision page, an "Already made" card sits above Transfers, using the same out → in row (no gain, no Why), plus `−4 × made_hits` if there were hits. In `render.py`, the headline still splits on the first ". ".
- [ ] **Step 4: Run** `pytest -q -m "not slow"`. Expected: all PASS.
- [ ] **Step 5: Commit** — `git commit -m "Decision page and log show transfers already made"`

### Task 5: Check the whole thing

- [ ] **Step 1:** Full suite: `pytest -q > log; tail log`. Expected: all pass.
- [ ] **Step 2:** Frozen hash `48874e2ab16b` and replay totals unchanged (model 793, you 764, average 735, last-3 716, PPG 666, do nothing 640).
- [ ] **Step 3:** GW15 rerun on a scratch copy of the 13:22 data with the two moves listed: headline "You've made 2 transfers. Make no more. Captain Haaland.", same XI and bench as the advice that week. Without the file: the advice is unchanged (Gomez → Gibbs-White, Isak → Barry, +1.6).
- [ ] **Step 4:** Look at the Decision page in the browser at desktop and phone width.
- [ ] **Step 5:** README: one line under the overrides section.
