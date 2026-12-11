# FPL v2 — Step 6: Fixtures, My Team, Explorer, Track Record and polish (design)

Status: DRAFT 2026-12-11, for your approval. Source: the v2 brief, section 6 ("Live
forward-test log", "Running dashboard"), 7 (My Team, Player Explorer, Fixtures, Track
Record; "clean, fast, mobile-friendly") and 8.6.

## Intent
The Decision Screen tells you what to do this week. Step 6 adds the pages you use to
check it and to look around: how your squad looks over the next few weeks (My Team), who
else is worth buying (Explorer), which teams have the good runs (Fixtures), and whether
the advice has actually been any good (Track Record). The goal is still overall rank:
these pages help you trust, question or override the advice, and Track Record is the
honest scoreboard for the whole project.

## Decided by you
- **Fixtures use the engine's own team ratings** (the xG-based attack and defence
  ratings that drive every projection), not FPL's 1–5 difficulty. The ticker always
  agrees with the advice. A switch shows "good to attack" or "good to defend".
- **Explorer is our own styled table.** Sort by tapping a header, filter by position,
  team, price and name, sparklines drawn on the server as small inline SVGs, no scripts.
  Each sort or filter reloads the page through the URL. Phones show 50 rows with "show
  more". Streamlit's built-in table (looks default) and a scripted table in a frame
  (awkward on phones) were turned down.
- **Track Record replays GW1–14 as well as the live weeks**, marked as a replay.
- **The model's own team, picking from GW1**, is a line on Track Record: the frozen model
  with the live chip rule, starting from its own GW1 squad and playing every week under
  real rules. It runs through GW14 now and is moved on after every finished gameweek.
- **Price-change timing and autosub-based bench order are Step 7**, each gated by the
  harness. Step 6 changes no advice.
- From earlier steps: worked out ahead by jobs, app only reads files; Jinja templates
  rendered with `st.html`; the Floodlight look; frozen settings (horizon 5, decay 0.85);
  2026-27 is the holdout and nothing is re-tuned.

## Facts checked at design time (2026-12-11)
- `predictions_log` is empty. Its first rows are written at the GW15 deadline (Sat 12 Dec
  13:30 UTC) and first scored after GW15 finishes.
- `element_history` (2026-27) has per-player, per-GW points, minutes, xG, xA, value
  (price), selected (ownership) and transfers: enough for sparklines and week-on-week
  changes. The `players` table has 110 columns from bootstrap-static.
- 2026-27 replays come from our own snapshots (`engine.history.own`), so they extend by
  themselves as gameweeks finish. Timings for GW1–14 on this PC: model with live chips
  20.6 s (793 pts), do nothing 3.3 s (640), ppg baseline 2.3 s (666), last-3 chaser
  2.2 s (716).
- `my_results` / the entry history hold your points (net of hits), total and overall
  rank for every GW. `events` holds the overall average score per GW.

## Goals
1. **Fixtures page**: 20 teams × next 6 GWs, each cell the opponent (caps = home), coloured
   by the engine's rating for that fixture; doubles show both opponents in one cell,
   blanks are marked. Attack / defend switch. Sort by easiest run (sum over the 6 GWs) or
   by team name.
2. **My Team page**: your 15 in formation, bench below in the advised order. Per player:
   xPts next GW and next 5, minutes confidence, next 5 fixtures coloured as in the ticker,
   EO (near you · top 10k) from the Step 4 sample when there is one, a one-line reason,
   and a "sell" mark when this week's advice sells him. Price and sell value shown.
3. **Explorer page**: every player in one table. Default columns: name, team, position,
   price, ownership, xPts next GW, xPts next 5, xMins, form points (last 5 GWs), season
   points, and a points sparkline of the last 8 GWs. Week-on-week change highlights on
   price, ownership, xPts and points (green up, red down, with the amount). Filters:
   position, team, max price, name search, "available only" (hides injured and
   suspended). Clicking a name opens a player page.
4. **Player page** (`?page=player&id=N`): every useful field for that player, grouped
   (price and ownership, season stats, per-90s, set pieces, status and news), the per-GW
   history as a table with sparklines for points, minutes, xGI and price, and his next 6
   fixtures.
5. **Track Record page**:
   - Season to date in one table and one cumulative-points line chart (inline SVG):
     **You** (real points, net of hits), **Model's own team** (replay + continued),
     **Advice on your squad** (live weeks only), **Do nothing**, **PPG baseline**,
     **Last-3 chaser**, **Overall average**. Replay weeks are shaded and labelled
     "replay".
   - Your overall rank by GW (line). The other lines get points only.
   - Per GW table: each line's points, with the gap between you and the model.
   - Forecast accuracy per GW: Spearman and precision@20 of projections vs actual points;
     captain hit rate from the sample job when there is one.
   - Chips: each chip played (yours and the model team's) with projected gain and actual
     points, as case studies.
6. **One navigation bar** on every page: Decision · My Team · Explorer · Fixtures · Chips
   · Track Record, highlighting the current page, usable on phones.
7. **Polish**:
   - The Step 5 deferred minors: "GW39 instead" at GW38; Free Hit card wording when only
     the Free Hit is used; the far-row fade also fading the sticky GW column on phones;
     the "half used" tile edge case; the decision job loading inputs twice.
   - Every page loads in under 2 s with fresh files (measured, reported).
   - Every page checked at phone width (375 px) and desktop.
   - The slow suite: mark the long-running tests so `pytest -q -m "not slow"` runs in
     under 30 s, while CI still runs everything.

## Non-goals
- No change to any advice: transfers, captain, bench, chips and the rank layer stay as
  they are.
- No price-change timing, no autosub bench order (Step 7).
- No editing ("keep Isak") or FPL login.
- No mini-leagues or rivals.
- No re-tuning on the replayed weeks; the replay only displays what the frozen model does.

## Anti-goals
- A replayed week that looks like a live one. Replay weeks are always labelled.
- A Track Record number with no source. Every line names where it comes from, and the
  model's own team shows its settings hash.
- Comparing lines over different weeks. Every total in one table covers the same GWs.
- A page that is wrong silently: a stale or missing file shows a banner, as the Chips page
  does now.
- Default-looking Streamlit widgets.

## Approach: worked out ahead, one file per page
This follows the existing pattern; there is one sensible way.

- **`jobs/board.py`** (after every snapshot, in `tick.after_snapshot`, its own try block)
  writes `data/board/<season>/<ts>.json` and `latest.json`. It holds what Fixtures, My
  Team, Explorer and the player page read:
  - the team ratings and the 6-GW fixture grid (both attack and defend values);
  - one row per player: the Explorer columns, xPts next GW and next 5 (the same
    projection the decision used), xMins, last-8-GW series for the sparklines, and last
    week's values for the change highlights;
  - your squad block for My Team, with reasons and the sell marks from the decision.
  - "Last week" means the values at the previous GW's last snapshot. For xPts it is the
    projection the engine made before the previous deadline: from `predictions_log` when
    present, otherwise recomputed walk-forward with data up to that deadline.
- **`jobs/track.py`** (after every `post_gw` snapshot, after scoring, its own try block)
  re-runs the 2026-27 replays (model with live chips and the three baselines, about 30 s),
  reads your history, the events averages, the scored `predictions_log` and the sample
  metadata, and writes `data/track/<season>/latest.json`. The replay is deterministic, so
  re-running it is the same as moving it on one week.
- **The app** gets four new routes (`?page=team|explorer|fixtures|track`, plus
  `?page=player&id=N`). Each reads its file, and sorting and filtering for Explorer happen
  in the app on the cached file, driven by query parameters. Stale and missing files show
  the same banners as the Chips page.
- Two other approaches were weaker. Working the pages out when the app opens would put
  ~30 s of replay and several projections on page load. One big file for everything would
  tie Track Record's 30 s replay to every snapshot.

## Details I decided (check these)
- **Rating colours**: for "attack", a fixture's value is the opponent's defence rating
  times the home/away factor (higher = easier to score against); for "defend", the
  opponent's attack rating likewise (lower = easier to keep a clean sheet). Five colour
  bands by quintile across all cells shown. A double's colour is its easier half, with a
  "2" badge.
- **Minutes confidence labels** from xMins: nailed ≥ 80, likely 60–79, rotation risk
  30–59, doubtful < 30.
- **Reasons** (My Team) are templated from the engine's numbers only: his xPts rank in
  his position, his fixture run (opponents and colours), xMins, and status news when
  flagged. Nothing is invented.
- **Advice on your squad** is scored as the logged XI with actual points, the captain's
  doubled (tripled with Triple Captain), minus the logged hit cost. No autosubs, labelled
  so. It only exists from GW15.
- **Model's own team** uses `backtest.chip_cases.live_variant` (the same chip rule the
  Decision Screen uses). Its starting squad is its own GW1 squad, not yours.
- **Explorer default sort**: xPts next 5, descending. 50 rows per page on every width,
  "show more" adds 50.
- Pages share one header and nav; the decision page keeps its current look.

## Tests
- Fixture grid: doubles show two opponents, blanks are marked, attack and defend values
  come from `team_strength`, and the easiest-run sort is right on a hand-built schedule.
- Board job: one row per player; sparkline series has up to 8 GWs, oldest first;
  week-on-week changes are right on a two-snapshot fixture; your squad block has 15
  players and the sell marks match the decision's outs.
- Explorer: each sort key and filter on a small table; unknown query values fall back to
  the defaults; "show more" paging.
- Track job: every line covers the same GWs; replay weeks are flagged; advice-on-squad
  scoring (captain doubled, hits taken off) on a hand-built log; empty `predictions_log`
  gives no live rows and no error.
- Render: each page renders from a fixture file, at phone and desktop, with stale and
  missing banners.
- The Step 5 minors each get a failing test first.
- Timings: board job and track job durations reported; page loads under 2 s.

## Validation I'll show you at the end
- Fixtures: the 6-GW ticker for GW15–20 with the easiest and hardest runs.
- Track Record: season totals for every line to GW14 (expected: you 764, model 793, do
  nothing 640, ppg 666, last-3 716), plus the overall average.
- Job and page timings; the full suite result; screenshots at desktop and phone width.

## Left to the builder
File and function names beyond those above; template structure; exact CSS; the SVG
chart drawing; test fixture contents; how query parameters are named.
