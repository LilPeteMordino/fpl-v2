# FPL v2 — Step 3: Decision Screen v1 (design)

Status: DRAFT, awaiting approval. Source: the v2 brief, sections 0 (principles 3–5), 7 and 8.3.

## Intent
One screen that tells you exactly what to do before the next deadline: transfers, then
captain and vice, then bench order. Each line has a one-click "why". It runs on the
Step 2 engine, unchanged. It is done when you can use it for a real gameweek, with GW16
(deadline Sat 19 Dec, 11:00 UTC) as the target.

## Decided by you
- **Look: A · Floodlight.** Dark navy ground (#0B1020), one lime accent (#C8F25A),
  Space Grotesk for headings and numbers, Inter for text. Desktop: a hero line, number
  tiles, transfer cards, captain and vice cards, and the XI on a pitch with the bench
  below. Phone: the same blocks in a single column, with the XI as a list. Mockups:
  https://claude.ai/artifact/2Gasoyo9Ydsmwn3SWjBbEW (the A and phone artboards).
- **The recommendation is worked out ahead of time.** The refresh job writes it after
  every snapshot, and the app only reads it.
- From earlier steps: Streamlit Community Cloud reads the repo; engine and UI are
  separate; Python 3.12.

## Goals
- Open in under 2 seconds and show, in this order: the deadline countdown and how old
  the data is; "do this" in one line with the total gain; transfers with their gain;
  captain and vice; the XI and the bench order; the chip state; alerts.
- Every transfer, captain choice and player has a "why" that opens in place.
- Look like the mockup on desktop and on a phone, not like default Streamlit.
- What the screen shows before a deadline is exactly what the predictions log records.

## Non-goals (later steps)
- Ownership/EO and Protect/Chase captaincy (Step 4). The captain card says so.
- The chip planner (Step 5). v1 only shows the chip state: no chip left, or chips
  available but none advised (see Chip line).
- My Team, Player Explorer, Fixtures and Track Record pages (Step 6).
- What-if editing ("keep Isak"), FPL login for real sell prices, notifications.

## Anti-goals (a failure even if it works)
- Showing advice from stale data without saying so.
- A screen that disagrees with what was logged for the same deadline.
- Invented reasons. Every "why" comes from numbers the engine actually used.
- Default-Streamlit look (sidebar, default widgets and fonts).

## Approaches considered
1. **Worked out ahead of time (chosen by you).** After each snapshot the refresh job
   runs the engine and writes a JSON "decision" file next to the data. The app reads the
   newest one. Fast, matches the log, and keeps every week's advice for the Step 6
   track record. The advice changes only when the data does.
2. **Worked out when the app opens.** The engine runs on load and is cached per
   snapshot. Less to set up and the base for what-ifs later, but slower (about 2 s on a
   PC, likely more on the free hosting), and it can drift from the log. Kept only as a
   fallback (below).

## Design

### 1. Projection breakdown (engine, small change)
`engine.model.project.project()` already adds up the points parts per fixture. It now
also returns them as columns: `pts_app, pts_att, pts_cs, pts_gc, pts_saves,
pts_bonus, pts_cards, pts_dc`. They sum to `xpts` (a test checks this to 1e-9).
Nothing else changes, so the backtest numbers stay identical. A test reruns one season's
projections and compares them with the old totals.

### 2. Decision payload (`engine/decision.py`, new, pure)
`build_decision(rec, players, teams, fixtures, events, snapshot_meta, now) -> dict`
turns the Step 2 `LiveRecommendation` into a JSON-ready dict, schema version 1:

- `meta`: schema version, season, gw, deadline (UTC), snapshot ts and kind,
  model_version, created_at.
- `summary`: transfer count, hits, total gain (decayed, as the engine measures it),
  free transfers before → after, bank after, projected GW points for the XI including
  the captain.
- `transfers[]`: out and in (id, name, team, position, price), each one's projections
  for the look-ahead GWs and their sum, the gain for the pair, and `why`.
- `captain`, `vice`: id, name, fixture text, xpts, why.
- `xi[]` (in formation order GK, DEF, MID, FWD) and `bench[]` (in the engine's order,
  GK first): id, name, position, team, fixture text (opponent short name, upper case at
  home and lower case away, as in the mockup; "BLANK" or two fixtures shown as such),
  xpts, xmins, `new` flag, captain/vice flag, why.
- `near_ties[]`: bench or XI choices within 0.1 projected points ("coin flips").
- `chip`: `{"state": "none_left" | "not_advised", "text": ...}`. Worked out from
  `my_chips` and the chip windows; v1 never advises one.
- `alerts[]`: `{"level": "ok" | "warn" | "info", "text": ...}` (rules below).
- `notes[]`: the engine's caveats (sell prices approximated, free transfers estimated).

**The "why" for a player** is built from the breakdown: expected minutes, the
fixture(s), the three biggest parts with their points (for example "goals and assists
2.6 · appearance 1.9 · bonus 0.4"), and any availability flag. **For a transfer**: the
two players' totals over the look-ahead, the per-GW difference, and the reason the pair
works together when one move pays for the other (the bank goes negative without it).
**For the captain**: the top 3 projections in your XI, so you can see the margin.

**Alerts**, squad players only:
- Injury or doubt: status not `a` or chance of playing under 100 → warn, with the FPL news text.
- Rotation risk: an XI player with expected minutes under 60 → warn.
- Price: from `price_change_projections` offset 0, likelihood −3 or lower → "very
  likely to fall", −2 → "likely to fall"; +2 or higher → "likely to rise" (info). Names
  are grouped into one line per kind.
- Nothing to report → one ok line: "No injuries or doubts in your squad."

### 3. Writing it (`jobs/decide.py`, new)
`write_decision(root, now)` runs `engine.live.recommend` with the frozen settings,
builds the payload, and writes `data/decisions/<season>/<snapshot_ts>.json` plus
`data/decisions/latest.json` (a copy). `jobs.tick.after_snapshot` calls it after every
snapshot kind (daily, pre_deadline, post_gw). For pre_deadline, `jobs.predict` reuses
the same recommendation object, so the log and the screen cannot differ. A failure is
logged as a warning and never blocks a snapshot, the same as predictions today. The
refresh workflow already commits everything under `data/`.

### 4. The app (`app/`, new)
- `app/streamlit_app.py`: the entry point. It hides Streamlit's chrome (menu, header,
  footer, sidebar), loads the newest decision file and the freshness status, and draws
  the page with `st.html`. Cached per file, keyed by its modification time.
- `app/render.py`: a pure function `render(payload, freshness, now) -> str` that fills
  one Jinja2 template (autoescaped) with the Floodlight CSS. A "why" is an HTML
  `<details>` element, so it opens without a rerun. The countdown is worked out when
  the page loads; it does not tick live.
- **Fallback:** if `latest.json` is missing, unreadable or older than the newest
  snapshot, the app runs the engine itself (cached per snapshot) and shows a small
  "worked out live" tag.
- **States:** data older than 26 h (the existing freshness rule) → an amber banner
  above everything. Deadline passed and no newer decision → "GW15 deadline passed; next
  advice after the next refresh", with the last advice dimmed underneath. A failed
  `my_picks` read → an error card, not a blank page.
- **Layout:** fluid, max width 1200 px. Two columns from about 900 px, one column below.
  The pitch turns into the phone list under 600 px.
- **Fonts:** Google Fonts (Inter, Space Grotesk), with system fonts as a fallback.
- **Dependencies:** `streamlit` and `jinja2` go in `app/requirements.txt` (which
  includes the root file), so the 15-minute refresh job does not install Streamlit.

### 5. Tests
- The breakdown parts sum to xpts; backtest totals are unchanged.
- `build_decision` on a saved snapshot fixture: the transfers balance the budget,
  11 + 4 players, formation valid, captain in the XI, the alerts fire at the stated
  thresholds, the chip state is right for "all used" and "some left".
- `render`: escapes names (a player called `<b>` stays text), contains no unfilled
  template holes, and shows the stale banner and the deadline-passed state.
- `write_decision` writes both files, and the predict path logs the same transfers
  and captain as the payload.
- App smoke test with `streamlit.testing.v1.AppTest`: it loads from a fixture data root
  with no exceptions.

### 6. Acceptance (show you before moving on)
- `pytest -q` passes, and the CI workflow stays green.
- The bot writes a GW16 decision before the GW16 deadline with no manual step.
- Screenshots of the real GW16 screen on desktop and phone width, next to the mockup.
- Load time measured locally on the decision file: under 2 seconds.
- Going live on Streamlit Community Cloud needs your login once. I'll give you the steps;
  until then it runs locally with `streamlit run app/streamlit_app.py`.

## My calls (check these)
- **Transfers you've already made don't show until the deadline.** FPL's public data
  shows your squad as of the last deadline. Once you've made the moves, the screen keeps
  recommending them until the gameweek starts. v1 says so under the transfers ("Based on
  your squad at the GW14 deadline. Already made these? You're done"). Fixing it properly
  needs your FPL login, which is out of scope.
- The decision file is rewritten after every snapshot (about 20 KB each), all kept in the
  repo, which is the Step 6 track record's raw material.
- Streamlit Community Cloud redeploys on every push, so a bot snapshot commit is what
  makes new advice appear.

## Left to the builder
File and function names beyond those above; the exact CSS; the Jinja2 template's
structure; how a two-fixture GW is written in the fixture text; test fixture contents.
