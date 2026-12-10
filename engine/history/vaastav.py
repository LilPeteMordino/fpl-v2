"""Download past seasons from the vaastav/Fantasy-Premier-League archive and store them
in our canonical schema under data/history/<season>/.

    python -m engine.history.vaastav 2022-23 2023-24 2024-25 2025-26
"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pandas as pd
import requests

from engine.config import load_config
from engine.history.canonical import canonical_gws

REPO = "vaastav/Fantasy-Premier-League"
RAW = f"https://raw.githubusercontent.com/{REPO}/{{sha}}/data/{{season}}/{{file}}"
HEADERS = {"User-Agent": "fpl-v2-pipeline/0.1"}


def _csv(sha: str, season: str, file: str) -> pd.DataFrame:
    r = requests.get(RAW.format(sha=sha, season=season, file=file), headers=HEADERS, timeout=120)
    r.raise_for_status()
    for enc in ("utf-8", "latin-1"):
        try:
            return pd.read_csv(io.BytesIO(r.content), encoding=enc)
        except UnicodeDecodeError:
            continue
    raise ValueError(f"cannot decode {season}/{file}")


def head_sha() -> str:
    """Pin downloads to one commit (git ls-remote avoids the GitHub API rate limit)."""
    import subprocess
    out = subprocess.run(["git", "ls-remote", f"https://github.com/{REPO}.git", "HEAD"],
                         capture_output=True, text=True, timeout=60, check=True).stdout
    return out.split()[0]


def download_season(season: str, dest_root: Path, sha: str) -> dict:
    dest = Path(dest_root) / season
    dest.mkdir(parents=True, exist_ok=True)
    gw = _csv(sha, season, "gws/merged_gw.csv")
    fixtures = _csv(sha, season, "fixtures.csv")
    raw_players = _csv(sha, season, "players_raw.csv")

    fx = fixtures.rename(columns={"id": "fixture", "event": "gw"})[
        ["fixture", "gw", "team_h", "team_a", "kickoff_time", "team_h_score", "team_a_score"]]
    players = raw_players.rename(columns={"id": "element"})[
        ["element", "code", "element_type", "team", "web_name", "now_cost"]]
    gws = canonical_gws(gw, fx, players, season)

    gws.to_parquet(dest / "gws.parquet", index=False)
    fx.to_parquet(dest / "fixtures.parquet", index=False)
    players.to_parquet(dest / "players.parquet", index=False)
    meta = {"source": REPO, "commit": sha, "season": season, "rows": len(gws),
            "gws": [int(gws.gw.min()), int(gws.gw.max())], "players": int(gws.element.nunique()),
            "has_defcon_stats": bool(gws["defensive_contribution"].notna().any())}
    (dest / "meta.json").write_text(json.dumps(meta, indent=1))
    return meta


def main(argv=None) -> int:
    seasons = (argv if argv is not None else sys.argv[1:]) or ["2022-23", "2023-24", "2024-25",
                                                               "2025-26"]
    root = Path(load_config().data_root) / "history"
    sha = head_sha()
    for s in seasons:
        print(download_season(s, root, sha))
    return 0


if __name__ == "__main__":
    sys.exit(main())
