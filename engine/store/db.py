"""Small SQLite store for things that are not API snapshots:
the forward-test predictions log, my transfers and my gameweek results."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

SCHEMA = """
CREATE TABLE IF NOT EXISTS predictions_log (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at      TEXT NOT NULL,
    gw              INTEGER NOT NULL,
    snapshot_ts     TEXT NOT NULL,
    model_version   TEXT NOT NULL,
    record_type     TEXT NOT NULL CHECK (record_type IN
                        ('player','captain','vice','transfer','squad','bench','chip')),
    element_id      INTEGER,
    projected_points REAL,
    payload_json    TEXT,
    actual_points   REAL,
    scored_at       TEXT
);
CREATE INDEX IF NOT EXISTS ix_pred_gw ON predictions_log (gw, record_type);

CREATE TABLE IF NOT EXISTS rank_log (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at         TEXT NOT NULL,
    gw                 INTEGER NOT NULL,
    snapshot_ts        TEXT NOT NULL,
    model_version      TEXT NOT NULL,
    kind               TEXT NOT NULL CHECK (kind IN ('protect','chase','differential')),
    element_id         INTEGER,
    payload_json       TEXT,
    actual_rank_change REAL,
    in_range           INTEGER,
    scored_at          TEXT
);
CREATE INDEX IF NOT EXISTS ix_rank_gw ON rank_log (gw);

CREATE TABLE IF NOT EXISTS my_transfers (
    time             TEXT NOT NULL,
    event            INTEGER NOT NULL,
    element_in       INTEGER NOT NULL,
    element_in_cost  INTEGER NOT NULL,
    element_out      INTEGER NOT NULL,
    element_out_cost INTEGER NOT NULL,
    PRIMARY KEY (time, element_in, element_out)
);

CREATE TABLE IF NOT EXISTS my_results (
    event                INTEGER PRIMARY KEY,
    points               INTEGER,
    total_points         INTEGER,
    rank                 INTEGER,
    overall_rank         INTEGER,
    bank                 INTEGER,
    value                INTEGER,
    event_transfers      INTEGER,
    event_transfers_cost INTEGER,
    points_on_bench      INTEGER,
    chip                 TEXT,
    updated_at           TEXT
);
"""

RESULT_COLS = ["event", "points", "total_points", "rank", "overall_rank", "bank", "value",
               "event_transfers", "event_transfers_cost", "points_on_bench"]
TRANSFER_COLS = ["time", "event", "element_in", "element_in_cost", "element_out",
                 "element_out_cost"]


def connect(path: Path) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


def _py(v):
    return None if pd.isna(v) else (v.item() if hasattr(v, "item") else v)


def upsert_my_results(conn: sqlite3.Connection, gw_history: pd.DataFrame,
                      chips: pd.DataFrame, updated_at: str) -> int:
    chip_by_gw = dict(zip(chips["event"], chips["name"])) if len(chips) else {}
    rows = []
    for r in gw_history[RESULT_COLS].itertuples(index=False):
        vals = [_py(v) for v in r]
        rows.append((*vals, chip_by_gw.get(vals[0]), updated_at))
    cols = RESULT_COLS + ["chip", "updated_at"]
    sql = (f"INSERT INTO my_results ({','.join(cols)}) VALUES ({','.join('?' * len(cols))}) "
           f"ON CONFLICT(event) DO UPDATE SET "
           + ",".join(f"{c}=excluded.{c}" for c in cols[1:]))
    with conn:
        conn.executemany(sql, rows)
    return len(rows)


def insert_my_transfers(conn: sqlite3.Connection, transfers: pd.DataFrame) -> int:
    if transfers.empty:
        return 0
    rows = [tuple(_py(v) for v in r) for r in transfers[TRANSFER_COLS].itertuples(index=False)]
    before = conn.total_changes
    with conn:
        conn.executemany(
            f"INSERT OR IGNORE INTO my_transfers ({','.join(TRANSFER_COLS)}) "
            f"VALUES ({','.join('?' * len(TRANSFER_COLS))})", rows)
    return conn.total_changes - before
