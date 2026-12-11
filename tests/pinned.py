"""The real data as it stood on 11 Dec 2026 (before GW15), for tests that check real numbers.

The bot adds snapshots to data/ all season; tests that read it directly would change their
answers with every gameweek. DATA is a temporary copy without anything newer than PIN_TS.
"""
from __future__ import annotations

import atexit
import json
import shutil
import tempfile
from pathlib import Path

LIVE = Path(__file__).resolve().parent.parent / "data"
PIN_TS = "20261211T0634Z"


def pin(src: Path, dst: Path, until: str = PIN_TS) -> Path:
    """Copy src's snapshots up to `until` into dst: manifest, tables, raw files."""
    dst.mkdir(parents=True, exist_ok=True)
    lines = [x for x in (src / "manifest.jsonl").read_text(encoding="utf-8").splitlines()
             if x.strip() and json.loads(x)["ts"] <= until]
    (dst / "manifest.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for f in [*src.glob("tables/*/*/*.parquet"), *src.glob("raw/*/*/*")]:
        stamp = f.name if f.suffix == ".parquet" else f.parent.name
        if stamp.split("_")[0] <= until:
            to = dst / f.relative_to(src)
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(f, to)
    return dst


def _make() -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="fpl-pinned-"))
    atexit.register(shutil.rmtree, tmp, ignore_errors=True)
    return pin(LIVE, tmp) if (LIVE / "manifest.jsonl").exists() else tmp


DATA = _make()
