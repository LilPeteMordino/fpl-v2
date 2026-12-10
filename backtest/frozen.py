"""Frozen settings: written by backtest.tune (on pre-holdout seasons only), read by run."""
from __future__ import annotations

import hashlib
import tomllib
from pathlib import Path

from engine.model.config import ModelConfig
from engine.opt.milp import TransferPolicy

FROZEN_PATH = Path(__file__).parent / "frozen.toml"
MODEL_KEYS = ("w_recent",)
POLICY_KEYS = ("horizon", "decay", "hit_margin", "ft_gain", "max_transfers")


def load_frozen(path: Path = FROZEN_PATH) -> tuple[ModelConfig, TransferPolicy, str]:
    if not path.exists():
        return ModelConfig(), TransferPolicy(), "UNFROZEN"
    text = path.read_text(encoding="utf-8")
    d = tomllib.loads(text)
    cfg = ModelConfig(**{k: d["model"][k] for k in MODEL_KEYS if k in d.get("model", {})})
    pol = TransferPolicy(**{k: d["policy"][k] for k in POLICY_KEYS if k in d.get("policy", {})})
    return cfg, pol, hashlib.sha256(text.encode()).hexdigest()[:12]


def write_frozen(cfg: ModelConfig, pol: TransferPolicy, note: str,
                 path: Path = FROZEN_PATH) -> str:
    lines = [f"# {note}", "[model]"]
    lines += [f"{k} = {getattr(cfg, k)!r}" for k in MODEL_KEYS]
    lines += ["", "[policy]"]
    lines += [f"{k} = {getattr(pol, k)!r}" for k in POLICY_KEYS]
    text = "\n".join(lines) + "\n"
    path.write_text(text, encoding="utf-8")
    return hashlib.sha256(text.encode()).hexdigest()[:12]
