"""Model settings. Feature switches exist so each can be ablated in the backtest."""
from __future__ import annotations

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class ModelConfig:
    w_recent: float = 0.5          # weight on last-6-appearance rates vs season rates
    rate_prior_minutes: float = 450  # shrinkage pseudo-minutes towards the prior rate
    recent_apps: int = 6
    minutes_window: int = 6        # team matches used for start/sub probabilities
    team_prior_matches: float = 6  # shrinkage of team strength towards average
    # feature switches (ablations)
    availability: str = "proxy"    # "proxy" (backtest) | "given" (live flags) | "off"
    xmins: bool = True             # False -> flat 90 x season start rate
    fixture_adj: bool = True       # False -> every opponent average
    defcon: bool = True            # False -> no DefCon term even in defcon seasons

    def with_(self, **kw) -> "ModelConfig":
        return replace(self, **kw)
