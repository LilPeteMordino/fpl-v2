"""Load project configuration from config.toml."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Config:
    entry_id: int | None = None
    base_url: str = "https://fantasy.premierleague.com/api/"
    user_agent: str = "fpl-v2-pipeline/0.1"
    min_interval_s: float = 1.0
    max_retries: int = 4
    timeout_s: float = 30
    data_root: Path = ROOT / "data"


def load_config(path: Path | None = None) -> Config:
    path = path or ROOT / "config.toml"
    raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    data_root = Path(raw.pop("data_root", "data"))
    if not data_root.is_absolute():
        data_root = Path(path).resolve().parent / data_root
    return Config(data_root=data_root, **raw)
