"""Write the model's pre-deadline projections and recommendations to predictions_log.

    python -m jobs.predict        (also run by jobs.tick after each pre_deadline snapshot)
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from backtest.frozen import load_frozen
from engine.config import load_config
from engine.decision import pair_transfers
from engine.live import recommend
from engine.store import db
from engine.store.snapshots import latest_table, read_manifest


def model_version(frozen_hash: str) -> str:
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True,
                             text=True).stdout.strip()
    except OSError:
        sha = ""
    return f"{sha or 'nogit'}+{frozen_hash}"


def _rank_rows(payload, created, gw, snap, ver) -> list[tuple]:
    """Step 4 rank-layer rows: Protect, Chase and differentials, from a v2 payload."""
    cap = (payload or {}).get("captain") or {}
    out = []
    for kind in ("protect", "chase"):
        b = cap.get(kind)
        if b:
            out.append((created, gw, snap, ver, kind, int(b["id"]), json.dumps(
                {**b, "recommended": cap.get("recommended") == kind,
                 "sample": payload.get("ownership")})))
    for d in (payload or {}).get("differentials") or []:
        out.append((created, gw, snap, ver, "differential", int(d["id"]), json.dumps(d)))
    return out


def write_predictions(root: Path, now: datetime, log=print, rec=None, payload=None) -> int:
    """rec: reuse a recommendation already made (so the screen and the log match).
    payload: the decision payload written from it; its captain and vice (which the rank
    layer may change to the Chase pick) are what gets logged."""
    cfg, pol, h = load_frozen()
    rec = rec or recommend(root, now, cfg, pol)
    ver = model_version(h)
    snap = read_manifest(root)[-1].ts
    created = now.isoformat(timespec="seconds")
    p = rec.projections[rec.projections["gw"] == rec.gw]
    rows = [(created, rec.gw, snap, ver, "player", int(r.element), float(r.xpts),
             json.dumps({"xmins": round(float(r.xmins), 1), "why": r.why}))
            for r in p.itertuples()]
    xp = p.set_index("element")["xpts"]
    cap = int(payload["captain"]["id"]) if payload else int(rec.captain)
    vice = int(payload["vice"]["id"]) if payload else int(rec.vice)
    rows.append((created, rec.gw, snap, ver, "captain", cap, float(xp[cap]), None))
    rows.append((created, rec.gw, snap, ver, "vice", vice, float(xp[vice]), None))
    tile = (payload or {}).get("chip") or {}
    chip = tile.get("chip") if tile.get("state") == "play" else None
    rows.append((created, rec.gw, snap, ver, "squad", None, float(xp.reindex(rec.xi).sum()),
                 json.dumps({"xi": rec.xi, "bench": rec.bench, "squad": rec.squad,
                             "free_transfers": rec.free_transfers, "bank": rec.bank,
                             "notes": rec.notes, "chip": chip,
                             "made": [list(x) for x in getattr(rec, "made", [])],
                             "made_hits": int(getattr(rec, "made_hits", 0))})))
    etype = latest_table(root, "players").set_index("id")["element_type"]
    for o, n in pair_transfers(rec.outs, rec.ins, etype):
        rows.append((created, rec.gw, snap, ver, "transfer", int(n), float(rec.gain),
                     json.dumps({"out": int(o), "in": int(n), "hits": rec.hits})))
    rank_rows = _rank_rows(payload, created, rec.gw, snap, ver)
    conn = db.connect(root / "app.sqlite")
    with conn:
        conn.executemany(
            "INSERT INTO predictions_log (created_at, gw, snapshot_ts, model_version, "
            "record_type, element_id, projected_points, payload_json) VALUES (?,?,?,?,?,?,?,?)",
            rows)
        conn.executemany(
            "INSERT INTO rank_log (created_at, gw, snapshot_ts, model_version, kind, "
            "element_id, payload_json) VALUES (?,?,?,?,?,?,?)", rank_rows)
    names = rec.projections.drop_duplicates("element").set_index("element")["web_name"]
    log(f"  GW{rec.gw} predictions: {len(p)} players; captain {names.get(cap)}, "
        f"vice {names.get(vice)}; transfers "
        f"{[(names.get(o), names.get(i)) for o, i in pair_transfers(rec.outs, rec.ins, etype)] or 'none'}"
        f" (gain {rec.gain:+.1f} over look-ahead, hits {rec.hits}); model {ver}")
    return len(rows)


def main() -> int:
    write_predictions(Path(load_config().data_root), datetime.now(timezone.utc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
