import pandas as pd

from engine.store.db import connect, insert_my_transfers, upsert_my_results
from engine.store.tables import build_tables


def test_init_is_idempotent(tmp_path):
    p = tmp_path / "app.sqlite"
    connect(p).close()
    conn = connect(p)
    names = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    assert {"predictions_log", "my_transfers", "my_results"} <= names


def test_upsert_results_keeps_latest(tmp_path, all_payloads):
    t = build_tables(all_payloads)
    conn = connect(tmp_path / "app.sqlite")
    n = upsert_my_results(conn, t["my_gw_history"], t["my_chips"], "t1")
    assert n == len(t["my_gw_history"])
    changed = t["my_gw_history"].copy()
    changed.loc[changed.index[-1], "points"] = 999
    upsert_my_results(conn, changed, t["my_chips"], "t2")
    rows = conn.execute("select count(*), max(points) from my_results").fetchone()
    assert rows == (n, 999)
    assert conn.execute("select chip from my_results where event=14").fetchone() == ("bboost",)


def test_transfers_dedupe(tmp_path, all_payloads):
    t = build_tables(all_payloads)["my_transfers"]
    conn = connect(tmp_path / "app.sqlite")
    assert insert_my_transfers(conn, t) == len(t)
    assert insert_my_transfers(conn, t) == 0
    assert insert_my_transfers(conn, pd.DataFrame()) == 0


def test_rank_log_added_to_existing_db(tmp_path):
    import sqlite3
    from engine.store import db
    p = tmp_path / "app.sqlite"
    old = sqlite3.connect(p)
    old.executescript(db.SCHEMA.split("CREATE TABLE IF NOT EXISTS rank_log")[0])
    old.close()
    conn = db.connect(p)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(rank_log)")]
    assert cols == ["id", "created_at", "gw", "snapshot_ts", "model_version", "kind",
                    "element_id", "payload_json", "actual_rank_change", "in_range", "scored_at"]
