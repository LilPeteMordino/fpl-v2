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
| `pytest -q` | full test suite (no network) |
| `python -m jobs.tick` | hourly scheduler: takes whatever snapshot is due |
| `python -m jobs.tick --dry-run` | show what is due without fetching it |
| `python -m jobs.refresh --kind daily` | force a snapshot (`daily`, `pre_deadline`, `post_gw --gw N`) |
| `python -m engine.freshness` | age of data and next deadline; exit 1 if stale |

## Data
- `data/manifest.jsonl`: one line per completed snapshot
- `data/tables/<table>/<season>/<ts>_<kind>.parquet`: tidy tables, never overwritten
- `data/raw/<season>/<ts>_<kind>/*.json.gz`: raw API responses (pre_deadline and post_gw only)
- `data/app.sqlite`: predictions_log, my_transfers, my_results
- `overrides/overrides.csv`: manual notes the engine reads (from Step 2)
