# FPL v2

Rank-focused FPL decision tool. Built one step at a time from the v2 brief.

- Step 1 (data pipeline) design: `docs/specs/2026-12-09-step1-pipeline-design.md`
- Step 1 plan: `docs/plans/2026-12-09-step1-pipeline.md`

## Setup (Windows)
```powershell
py -3.12 -m venv $env:USERPROFILE\.venvs\fpl-v2   # venv kept outside OneDrive
& $env:USERPROFILE\.venvs\fpl-v2\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Commands
| Command | What it does |
|---|---|
| `pytest -q` | full test suite (no network), about 4 min |
| `pytest -q -m "not slow"` | quick set, under 30 s |
| `python -m jobs.tick` | hourly scheduler: takes whatever snapshot is due |
| `python -m jobs.tick --dry-run` | show what is due without fetching it |
| `python -m jobs.refresh --kind daily` | force a snapshot (`daily`, `pre_deadline`, `post_gw --gw N`) |
| `python -m engine.freshness` | age of data and next deadline; exit 1 if stale |

## Decision Screen (Step 3)
The bot writes `data/decisions/latest.json` after every snapshot (`python -m jobs.decide` does
the same by hand). The app only reads it; if it is missing or older than the newest snapshot,
the app works the advice out itself and shows "worked out live".

Run it locally:

    pip install -r app/requirements.txt
    streamlit run app/streamlit_app.py

Put it online (once, with your own login): on share.streamlit.io choose "Create app", pick this
repository, branch `main`, main file `app/streamlit_app.py`, Python 3.12. It redeploys on every
push, so each bot snapshot commit brings new advice.

## Rank layer (Step 4)

After each deadline (20+ minutes, once picks are visible) the hourly **ownership sample**
workflow (`.github/workflows/sample.yml`, `python -m jobs.sample`) reads 1,000 managers within
±500k places of your overall rank and 1,000 from the top 10k, about 35 minutes at one
request a second. It stores only their ranks, totals and picks (no names, no entry ids)
under `data/ownership/<season>/`, then rewrites the decision file.

The Decision Screen then shows EO for every player (near you · top 10k), a Protect and a
Chase captain with the expected rank change and a likely range (5,000 simulated gameweeks
against the near-you sample), and up to five differentials. All of it is tagged
**Unvalidated**: there is no ownership history to backtest it on, so each week's picks go to
the `rank_log` table and are scored against your actual rank change after the gameweek.

The points distributions the simulation draws from (`engine/rank/points_table.parquet`) come
from 2023-24 to 2025-26 only; rebuild with `python -m engine.rank.points`.

## Overrides: what you know that FPL doesn't show yet
Edit `overrides.toml` on GitHub (on a phone: open the file, tap the pencil, add an entry, then
Commit changes). The pages rework within a few minutes.

```toml
[[player]]
name = "Saka"      # as the app shows it; add team = "ARS" if two players share the name
gw = 16            # or a range such as [16, 18]; it expires by itself
plays = 50         # % chance he plays. Replaces FPL's figure for those gameweeks
note = "Manager hinted he'll be rested"
```

`plays` is the chance he plays that match, so `plays = 100` on a player just back from a long
injury projects a normal match, where the model alone would expect very few minutes. Leave it
out to add a note that never changes points. A mistake is ignored and explained on the
Decision page.

**Transfers you've already made.** FPL shows your new team only after the deadline. List each
move made for the next deadline and the advice, chip plan and squad pages start from your new
team. Moves are checked like real ones (the bank once, after all of them), each uses a free
transfer, and the entry expires after the deadline.

```toml
[[transfer]]
gw = 16
out = "Gomez"
in = "Gibbs-White"   # add in_team = "NFO" if two players share the name
```

## Who can play, match by match (Step 7)
| FPL says | Next gameweek | Later gameweeks |
|---|---|---|
| 25 / 50 / 75% chance | that chance | 100% |
| Suspended until a date | 0 before the date, 100% from it | the same |
| Expected back on a date | 0 until FPL raises his chance | 0 before the date, 100% from it |
| Unknown return date, or left the club | 0 | 0 |
| On loan, facing his parent club | 0 that gameweek | 0 that gameweek |

This corrects facts the projection used to miss. It is not a backtested gain: past flags were
never archived, so there is nothing to test it on. The backtest and the Track Record replay
don't use it. Price alerts are FPL's own forecast, also marked unvalidated, and never change
the transfer advice.

## Data
- `data/manifest.jsonl`: one line per completed snapshot
- `data/tables/<table>/<season>/<ts>_<kind>.parquet`: tidy tables, never overwritten
- `data/raw/<season>/<ts>_<kind>/*.json.gz`: raw API responses (pre_deadline and post_gw only)
- `data/app.sqlite`: predictions_log, my_transfers, my_results
- `overrides.toml`: what you know that FPL does not show yet; see Overrides

## If the scheduled refresh stops
- cron-job.org starts the refresh every 15 minutes (setup and errors: `docs/setup-refresh-trigger.md`). Check its history first, then whether the GitHub token has expired. GitHub's own schedule is only a backup.
- A deadline with no pre-deadline snapshot fails one run, for example "GW15 had no pre-deadline snapshot".
- Check the Actions tab for "refresh data" runs (every 15 min at :07/:22/:37/:52 UTC; GitHub often skips some).
- GitHub can drop or delay a schedule after a repo is created or its visibility changes. Any push to `main` registers it again.
- GitHub disables schedules in repos with no activity for 60 days. The refresh's own data commits keep this repo active.
- You can always run it by hand: Actions → refresh data → Run workflow.
