"""Required-field checks so a silent FPL schema change fails loudly instead of corrupting data."""
from __future__ import annotations

from typing import Any


class SchemaError(ValueError):
    def __init__(self, name: str, missing: list[str]):
        self.name, self.missing = name, missing
        super().__init__(f"{name}: missing required field(s): {', '.join(missing)}")


ELEMENT_FIELDS = [
    "id", "web_name", "team", "element_type", "status", "news", "now_cost",
    "chance_of_playing_next_round", "chance_of_playing_this_round", "selected_by_percent",
    "transfers_in_event", "transfers_out_event", "minutes", "starts", "total_points",
    "expected_goals", "expected_assists", "expected_goals_conceded",
    "defensive_contribution", "ep_next",
]
TEAM_FIELDS = ["id", "name", "short_name", "strength_attack_home", "strength_attack_away",
               "strength_defence_home", "strength_defence_away"]
EVENT_FIELDS = ["id", "deadline_time", "finished", "is_current", "is_next"]
CHIP_FIELDS = ["id", "name", "start_event", "stop_event"]
FIXTURE_FIELDS = ["id", "event", "team_h", "team_a", "kickoff_time", "finished", "started",
                  "team_h_difficulty", "team_a_difficulty"]
LIVE_STAT_FIELDS = ["minutes", "total_points", "bonus", "bps", "defensive_contribution"]
HISTORY_ROW_FIELDS = ["element", "fixture", "round", "minutes", "total_points", "value"]

TOP_LEVEL = {
    "bootstrap": ["elements", "teams", "events", "chips", "element_types"],
    "entry": ["id", "summary_overall_points", "summary_overall_rank", "current_event"],
    "history": ["current", "past", "chips"],
    "picks": ["picks", "entry_history", "active_chip"],
    "live": ["elements"],
    "element_summary": ["history", "fixtures"],
    "standings": ["standings"],
}
STANDING_FIELDS = ["entry", "rank", "total"]


def _missing(obj: dict, fields: list[str], prefix: str = "") -> list[str]:
    return [prefix + f for f in fields if f not in obj]


def validate(name: str, payload: Any) -> None:
    missing: list[str] = []
    if name == "fixtures":
        if not isinstance(payload, list) or not payload:
            raise SchemaError(name, ["<non-empty list>"])
        missing = _missing(payload[0], FIXTURE_FIELDS)
    elif name == "transfers":
        if not isinstance(payload, list):
            raise SchemaError(name, ["<list>"])
        if payload:
            missing = _missing(payload[0], ["element_in", "element_out", "event", "time",
                                            "element_in_cost", "element_out_cost"])
    else:
        if not isinstance(payload, dict):
            raise SchemaError(name, ["<object>"])
        missing = _missing(payload, TOP_LEVEL.get(name, []))
        if not missing and name == "bootstrap":
            missing = (_missing(payload["elements"][0], ELEMENT_FIELDS, "elements.")
                       + _missing(payload["teams"][0], TEAM_FIELDS, "teams.")
                       + _missing(payload["events"][0], EVENT_FIELDS, "events.")
                       + _missing(payload["chips"][0], CHIP_FIELDS, "chips."))
        elif not missing and name == "live" and payload["elements"]:
            missing = _missing(payload["elements"][0]["stats"], LIVE_STAT_FIELDS, "stats.")
        elif not missing and name == "standings":
            res = payload["standings"].get("results") if isinstance(payload["standings"], dict) else None
            if res is None:
                missing = ["standings.results"]
            else:
                missing = sorted({m for r in res for m in _missing(r, STANDING_FIELDS, "results.")})
        elif not missing and name == "element_summary" and payload["history"]:
            missing = _missing(payload["history"][0], HISTORY_ROW_FIELDS, "history.")
    if missing:
        raise SchemaError(name, missing)
