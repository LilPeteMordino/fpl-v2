# Step 1 Pipeline Implementation Plan

> Executed natively in this session (you said "build it").

**Goal:** Scheduled, atomic, never-overwriting snapshots of the FPL API as raw gz JSON + tidy parquet, with a freshness check, stopping at the GitHub hold point.

**Architecture:** `engine/ingest` fetches, `engine/store` turns responses into tables and writes snapshots, `jobs/` decides when to run and runs it. Everything is driven by a `data/manifest.jsonl` index of completed snapshots.

**Tech stack:** Python 3.12, requests, pandas, pyarrow, pytest. Venv at `%USERPROFILE%\.venvs\fpl-v2`.

**Spec:** `docs/specs/2026-12-09-step1-pipeline-design.md`

## Global constraints
- Engine never imports streamlit. No network in tests.
- A snapshot that exists is never overwritten; snapshots are written to staging and moved into place only when complete.
- Timestamps are UTC, format `YYYYMMDDTHHMMZ`; season label like `2026-27`, taken from the GW1 deadline.
- ~1 request/s, generic User-Agent `fpl-v2-pipeline/0.1`, no personal data in requests.
- The entry's personal names (`player_first_name`, `player_last_name`) are dropped before storing.

## Facts found in the live API (2026-12-09)
- `bootstrap.chips`: 8 rows, two sets (start/stop 1|2–19, 20–38). Stored as a `chips` table.
- Set-piece order and price-change projections are in `elements`. Overrides therefore cover only rotation risk and press-conference notes, plus manual set-piece corrections.
- 503 "The game is being updated" happens around GW rollover and is treated as retryable.

## Review focus
1. GitHub cron runs late or a tick is skipped → the next tick inside the window still takes the pre-deadline snapshot (window 60–150 min).
2. A deadline moves after the last snapshot → each tick re-reads events live, so it uses the new time.
3. The API returns the "game updating" page or a 5xx mid-run → no partial snapshot, no manifest line, non-zero exit.
4. Two ticks fire close together → the second sees the manifest entry and does nothing.
5. FPL renames or removes a required field → ingest fails naming the field, never stores silently.

---

### Task 1: Scaffold + HTTP client
Files: `pyproject.toml` (pytest `pythonpath=["."]`), `config.toml`, `.gitignore`, `engine/__init__.py`, `engine/config.py`, `engine/ingest/client.py`, `tests/test_client.py`.
- `Config` dataclass loaded from `config.toml`: `entry_id=313412`, `base_url`, `user_agent`, `min_interval_s=1.0`, `max_retries=4`.
- `FplClient(config, session=None, sleep=time.sleep).get_json(path) -> dict|list`; raises `GameUpdating` (503 or body containing "The game is being updated") after retries and `FplHttpError` for other failures. Retries 5xx/timeouts with backoff 2,4,8,16 s.
- Tests: retries then succeeds; game-updating raises `GameUpdating`; 404 raises without retry; the rate limit calls sleep.

### Task 2: Endpoints + validation + golden fixtures
Files: `engine/ingest/endpoints.py`, `engine/ingest/validate.py`, `tests/golden/*.json` (trimmed real captures with names removed), `tests/test_endpoints.py`.
- `bootstrap(c)`, `fixtures(c)`, `entry(c,id)`, `entry_history(c,id)`, `entry_transfers(c,id)`, `entry_picks(c,id,gw)`, `event_live(c,gw)`, `element_summary(c,pid)`.
- `validate(name, payload)` checks required keys per endpoint (elements: id, status, now_cost, chance_of_playing_next_round, selected_by_percent, minutes, starts, expected_goals, defensive_contribution, ...); raises `SchemaError(name, missing)`.
- Tests: golden payloads pass; dropping `now_cost` raises SchemaError naming it.

### Task 3: Tables
Files: `engine/store/tables.py`, `tests/test_tables.py`.
- `season_label(bootstrap) -> str`; `next_event(bootstrap) -> dict|None`; `current_event(bootstrap)`.
- `build_tables(payloads: dict[str, Any]) -> dict[str, DataFrame]` for the payloads present: `players`, `teams`, `events`, `chips`, `fixtures`, `my_entry`, `my_gw_history`, `my_chips`, `my_transfers`, `my_picks`, `live`, `element_history`. Nested values are serialised to JSON strings; numeric strings (`selected_by_percent`, `expected_goals`, ...) are cast to float.
- Tests: chips table has 8 rows and set boundaries 19/20; player row count matches golden; `players.now_cost` is int, `expected_goals` is float; fixture double-gameweek count per team is computed correctly on golden.

### Task 4: Snapshot writer + manifest
Files: `engine/store/snapshots.py`, `tests/test_snapshots.py`.
- `write_snapshot(root, ts, kind, season, gw, raw: dict|None, tables: dict) -> SnapshotRecord`. Stages under `root/.staging/`, then moves to `raw/<season>/<ts>_<kind>/` and `tables/<t>/<season>/<ts>_<kind>.parquet`, then appends one JSON line to `manifest.jsonl`. Raises `SnapshotExists` if any target exists.
- `read_manifest(root) -> list[SnapshotRecord]`.
- Tests: second write with the same ts+kind raises and leaves the first intact; a simulated failure mid-write leaves no targets and no manifest line; staging is cleaned up.

### Task 5: SQLite + overrides
Files: `engine/store/db.py`, `overrides/overrides.csv`, `tests/test_db.py`.
- `init_db(path)` creates `predictions_log`, `my_transfers`, `my_results`; `upsert_my_results(conn, df)`, `insert_my_transfers(conn, df)` (unique on time+element_in+element_out).
- Tests: init is idempotent; upserting a GW twice keeps one row with the latest values.

### Task 6: Scheduler + refresh job + freshness
Files: `jobs/__init__.py`, `jobs/schedule.py`, `jobs/refresh.py`, `jobs/tick.py`, `engine/freshness.py`, `tests/test_schedule.py`, `tests/test_freshness.py`.
- `decide(now, events, fixtures, manifest) -> list[str]` from {"daily","pre_deadline","post_gw"}: daily if the last daily is more than 20 h old; pre_deadline if 60 ≤ minutes to next deadline ≤ 150 and none exists for that GW; post_gw if every fixture of the latest started GW is `finished` and none exists for that GW.
- `run(kind, now, client, root)` fetches what the design table lists, validates, builds tables, writes the snapshot, updates SQLite.
- `python -m jobs.tick` = fetch bootstrap+fixtures → decide → run each. `python -m jobs.refresh --kind K`.
- `freshness.status(now, manifest, next_deadline) -> dict` with keys age_hours, last_kind, next_deadline, pre_deadline_done, stale (stale = age > 26 h, or inside 60 min of the deadline with no pre_deadline). CLI prints it.
- Tests: window edges at 59/60/150/151 min; lagged tick at 95 min still fires; no double-fire; a moved deadline is honoured; post_gw waits for the final fixture; freshness stale cases.

### Task 7: Real runs + hold point
- `pytest -q` passes. Real `refresh --kind daily`, `pre_deadline` (forced), `post_gw` (GW14) locally; report sizes, timings, row counts, freshness output. Commit locally. Stop and ask for the repo URL.
