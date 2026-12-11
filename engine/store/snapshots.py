"""Atomic, append-only snapshot storage.

Layout under `root` (normally data/):
  raw/<season>/<ts>_<kind>/<name>.json.gz
  tables/<table>/<season>/<ts>_<kind>.parquet
  manifest.jsonl   one line per completed snapshot (written last)

A snapshot is staged in root/.staging and only moved into place once every file is
written. If any move fails, files already moved are removed again, so a snapshot is
either fully present (with a manifest line) or absent. Existing snapshots are never
overwritten.
"""
from __future__ import annotations

import gzip
import json
import os
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

TS_FORMAT = "%Y%m%dT%H%MZ"
KINDS = ("daily", "pre_deadline", "post_gw")


class SnapshotExists(FileExistsError):
    pass


@dataclass
class SnapshotRecord:
    ts: str
    kind: str
    season: str
    gw: int | None
    next_gw: int | None = None
    next_deadline: str | None = None
    created_at: str = ""
    raw: list[str] = field(default_factory=list)
    tables: dict[str, int] = field(default_factory=dict)
    requests: int = 0

    @property
    def time(self) -> datetime:
        return datetime.strptime(self.ts, TS_FORMAT).replace(tzinfo=timezone.utc)


def format_ts(now: datetime) -> str:
    return now.astimezone(timezone.utc).strftime(TS_FORMAT)


def read_manifest(root: Path) -> list[SnapshotRecord]:
    path = Path(root) / "manifest.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(SnapshotRecord(**json.loads(line)))
    return out


def _targets(root: Path, ts: str, kind: str, season: str, raw_names, table_names):
    sid = f"{ts}_{kind}"
    raw = {n: root / "raw" / season / sid / f"{n}.json.gz" for n in raw_names}
    tables = {n: root / "tables" / n / season / f"{sid}.parquet" for n in table_names}
    return raw, tables


def write_snapshot(
    root: Path,
    ts: str,
    kind: str,
    season: str,
    gw: int | None,
    raw: dict[str, Any] | None,
    tables: dict[str, pd.DataFrame],
    meta: dict[str, Any] | None = None,
) -> SnapshotRecord:
    if kind not in KINDS:
        raise ValueError(f"unknown snapshot kind {kind!r}")
    root = Path(root)
    raw = raw or {}
    if any(r.ts == ts and r.kind == kind for r in read_manifest(root)):
        raise SnapshotExists(f"snapshot {ts}_{kind} already in manifest")
    raw_t, table_t = _targets(root, ts, kind, season, raw, tables)
    existing = [p for p in [*raw_t.values(), *table_t.values()] if p.exists()]
    if existing:
        raise SnapshotExists(f"snapshot files already exist: {existing[0]}")

    stage = root / ".staging" / f"{ts}_{kind}"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    moved: list[Path] = []
    try:
        plan: list[tuple[Path, Path]] = []
        for name, payload in raw.items():
            src = stage / "raw" / f"{name}.json.gz"
            src.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(src, "wt", encoding="utf-8") as fh:
                json.dump(payload, fh, separators=(",", ":"))
            plan.append((src, raw_t[name]))
        for name, df in tables.items():
            src = stage / "tables" / f"{name}.parquet"
            src.parent.mkdir(parents=True, exist_ok=True)
            df = df.copy()
            df.insert(0, "snapshot_ts", ts)
            df.to_parquet(src, index=False)
            plan.append((src, table_t[name]))
        for src, dst in plan:
            dst.parent.mkdir(parents=True, exist_ok=True)
            os.replace(src, dst)
            moved.append(dst)
        rec = SnapshotRecord(
            ts=ts, kind=kind, season=season, gw=gw,
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            raw=sorted(str(p.relative_to(root).as_posix()) for p in raw_t.values()),
            tables={n: int(len(df)) for n, df in tables.items()},
            **(meta or {}),
        )
        with open(root / "manifest.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(asdict(rec)) + "\n")
        return rec
    except BaseException:
        for p in moved:
            p.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        try:
            (root / ".staging").rmdir()
        except OSError:
            pass


def load_table(root: Path, table: str, season: str | None = None) -> pd.DataFrame:
    """Concatenate every snapshot of one table (optionally one season)."""
    base = Path(root) / "tables" / table
    pattern = f"{season}/*.parquet" if season else "*/*.parquet"
    files = sorted(base.glob(pattern))
    if not files:
        return pd.DataFrame()
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def latest_table(root: Path, table: str) -> pd.DataFrame:
    files = sorted((Path(root) / "tables" / table).glob("*/*.parquet"))
    return pd.read_parquet(files[-1]) if files else pd.DataFrame()


def player_history(root: Path, season: str) -> pd.DataFrame:
    """element_history for a season, the newest copy of each player-fixture row."""
    h = load_table(root, "element_history", season)
    if not len(h):
        return h
    return h.sort_values("snapshot_ts").drop_duplicates(["element", "fixture"], keep="last")
