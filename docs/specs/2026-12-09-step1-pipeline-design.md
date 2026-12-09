# FPL v2 — Step 1: Data pipeline (design)

Status: APPROVED 2026-12-09. Changes made during the build are listed at the end. Source brief: the "FPL v2: Rebuild Brief" (sections 1, 2, 8.1).

## Intent
Data must be fresh before every deadline with no manual step, history must never be
overwritten, and the gaps the API doesn't archive (availability, ownership, prices)
must be logged by us from today on. Everything later (backtest, Decision Screen, EO)
reads from this layer.

## Decided by you
- Hosted in a new GitHub repo; GitHub Actions does the scheduled refresh and commits snapshots; Streamlit Community Cloud reads them later.
- Storage: raw API JSON (gzipped) + tidy parquet tables per snapshot; a small SQLite file only for `predictions_log`, my transfers and results.
- Python 3.12. Entry (team) ID 313412, stored in `config.toml`.

## Approaches considered (refresh scheduling)
1. **Fixed cron times only** (e.g. daily 06:00 UTC). Simple, but cannot guarantee a snapshot ~90 min before a deadline, since deadlines move (midweek rounds, rearranged GWs).
2. **Hourly "should I run?" cron + daily refresh (chosen, my call).** A daily run at 06:00 UTC, plus an hourly job that reads the next deadline from the last snapshot and only fetches when it is 60–150 min before it and no pre-deadline snapshot exists yet. GitHub cron can lag 10–30 min, so the window is wide. One more trigger after a gameweek's last match finishes pulls the scoring data.
3. **External scheduler** (a cloud function or your PC). More precise timing, but it's another service to look after. Rejected.

## Layout
```
engine/            pure Python, no Streamlit
  ingest/client.py   HTTP client: retries, backoff, ~1 req/s, generic User-Agent
  ingest/endpoints.py  one function per endpoint
  store/snapshots.py   write raw + parquet; refuses to overwrite an existing snapshot
  store/tables.py      JSON -> tidy DataFrames (players, teams, fixtures, events, chips, ...)
  store/db.py          SQLite schema (predictions_log, my_transfers, my_results)
  freshness.py         age of latest snapshot vs next deadline
jobs/
  refresh.py         python -m jobs.refresh --kind daily|pre_deadline|post_gw [--force]
  schedule.py        decides if an hourly tick should run (pure function, tested)
data/
  raw/<season>/<YYYYMMDDTHHMMZ>_<kind>/<endpoint>.json.gz
  tables/<table>/<season>/<YYYYMMDDTHHMMZ>.parquet
  app.sqlite
tests/  + tests/golden/ (real API responses captured once, trimmed)
config.toml   entry_id, user-agent, rate limit
.github/workflows/refresh.yml, ci.yml
```

## What each run pulls
| Kind | When | Pulls | Raw JSON kept? |
|---|---|---|---|
| daily | 06:00 UTC | bootstrap-static, fixtures, entry, entry history, current picks | no, parquet only (keeps the repo small) |
| pre_deadline | 60–150 min before each deadline | same as daily | yes |
| post_gw | first hourly tick after all GW fixtures are `finished` | event live, element-summary for every player (~700 calls, ~12 min), entry picks/history | yes |

Size estimate: about 15–25 MB/season of raw gz plus small parquet. That's fine for git.

Self-archived gaps (brief §2): every run writes a `player_state` table with status,
chance_of_playing, news, price, selected_by_percent and transfers in/out per player, so
availability, ownership and price history build up from today.

Not in Step 1: the top-manager EO sample (Step 4), historical seasons (Step 2) and
`overrides` (I'll create the empty file and its schema now; it gets used in Step 2).

## Failure handling
- API down / 5xx: retry with backoff, then fail the job loudly (red run in Actions). It never writes a partial snapshot: files go to a temp dir and are moved into place only after all of them succeed.
- The API sometimes returns "The game is being updated" during GW transitions. This is detected and retried later, not stored.
- Schema drift: ingest validates the required fields and fails with a clear message if FPL renames or removes one.

## Tests (pytest -q)
- Parsing golden responses into tables: row counts, dtypes, required columns.
- Snapshot writer never overwrites and is atomic (no partial dirs).
- `schedule.py`: hits the window for normal, midweek and rearranged deadlines; doesn't double-fire; handles lag.
- Freshness: correctly flags a missing pre-deadline snapshot.
- Client: retries and the "game being updated" response, using a mocked HTTP layer (no network in tests).
- `chips` field present and parsed (verifies the two-set chip rule against the live API at build time).

## Acceptance (brief 8.1)
`pytest -q` passes; one real run of each kind succeeds locally; the Actions workflow
runs on GitHub and commits a snapshot; `python -m engine.freshness` shows the latest
snapshot's age and the next deadline.

## My calls (please check)
- Virtual env lives outside OneDrive (`%USERPROFILE%\.venvs\fpl-v2`). OneDrive syncing thousands of venv files is slow and can lock them.
- `app.sqlite` is committed to the repo but only written by jobs, never by the hosted app.
- Dependencies: requests, pandas, pyarrow, pytest only.
- The repo can be private; the data is public, but your entry history is yours.

## Build order and hold point
1. Local build: package, ingest, snapshot storage, SQLite schema, tests, and one real
   run of each kind on this PC. Local `git init` and commits.
2. **HOLD POINT: GitHub repo.** The build stops here. I'll show you the local results
   and test numbers, then ask you to create an empty GitHub repo (name it what you
   like) and send me its URL. Nothing touches GitHub until you do.
3. After you reply: I set the remote and add the Actions workflows; you push (it uses
   your GitHub login); then we check that the first scheduled run commits a snapshot.

## UI requirement (recorded now, applies from Step 3)
The UI must look beautiful, not like default Streamlit: a deliberate visual design
(type, colour, spacing, clear hierarchy on the Decision Screen), still mobile-friendly
and fast. Before any UI code in Step 3, I'll show you mockups to react to and get your
sign-off on the look. Step 1 has no UI, so nothing changes in this step's build.

## Changes made during the build (2026-12-09)
- **The API has more than the brief assumed.** `elements` now carries set-piece order (`penalties_order`, `corners_and_indirect_freekicks_order`, `direct_freekicks_order`), price-change projections (`price_change_projections`, `price_change_hourly_rate`) and `defensive_contribution` (also per match). The overrides file shrinks to rotation risk, press notes and manual set-piece corrections.
- **Chips confirmed from the API:** 8 rows, two sets, GW1/2–19 and GW20–38 (Wildcard and Free Hit start at GW2).
- **No separate `player_state` table.** The full `players` table is stored on every run and already includes status, news, chance of playing, price, ownership and transfers, so it is the availability/ownership archive.
- **`post_gw` element history:** the first post_gw run backfills every player's full season; later runs keep only that GW's per-fixture rows. Raw element-summary JSON is not kept (about 2 MB/GW for nothing the parquet lacks).
- **Daily is skipped** when a pre_deadline or post_gw snapshot runs in the same tick (they pull a superset), and runs once per day after 06:00 UTC otherwise.
- **The deadline helpers** live in `engine/gameweeks.py` so the engine never imports `jobs/`.
- **`--data-root`** on `jobs.refresh` writes trial runs elsewhere, so a forced pre_deadline doesn't mark the real one as done.
