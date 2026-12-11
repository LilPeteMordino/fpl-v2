"""Where the app's payload comes from: the bot's decision file, else worked out live."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from engine.decision import SCHEMA_VERSION
from engine.store.snapshots import read_manifest


def newest_snapshot_ts(root: Path) -> str:
    return read_manifest(Path(root))[-1].ts


def _usable(path: Path, newest_ts: str) -> dict | None:
    try:
        p = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ok = (isinstance(p, dict) and p.get("schema") in (1, SCHEMA_VERSION)
          and p.get("meta", {}).get("snapshot_ts") == newest_ts)
    return p if ok else None


def load_decision(root: Path, now: datetime) -> tuple[dict, bool]:
    """(payload, live_computed). The file wins when it matches the newest snapshot."""
    root = Path(root)
    p = _usable(root / "decisions" / "latest.json", newest_snapshot_ts(root))
    if p is not None:
        return p, False
    from jobs.decide import make_decision
    return make_decision(root, now), True


def _load_doc(root: Path, folder: str) -> tuple[dict | None, str]:
    """(doc, status) for a job's latest.json: "ok", "stale" (made from an older snapshot)
    or "missing"."""
    root = Path(root)
    try:
        p = json.loads((root / folder / "latest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, "missing"
    if not isinstance(p, dict) or p.get("schema") != 1 or "meta" not in p:
        return None, "missing"
    ts = p.get("meta", {}).get("snapshot_ts")
    return p, "ok" if ts == newest_snapshot_ts(root) else "stale"


def load_plan(root: Path) -> tuple[dict | None, str]:
    return _load_doc(root, "chips")


def load_board(root: Path) -> tuple[dict | None, str]:
    return _load_doc(root, "board")


def load_track(root: Path) -> tuple[dict | None, str]:
    """Written only after a finished gameweek, so it is stale when a newer post_gw snapshot
    exists, not merely a newer daily one."""
    root = Path(root)
    doc, status = _load_doc(root, "track")
    if doc is None:
        return doc, status
    done = [r.ts for r in read_manifest(root) if r.kind == "post_gw"]
    return doc, "stale" if done and done[-1] > doc["meta"]["snapshot_ts"] else "ok"
