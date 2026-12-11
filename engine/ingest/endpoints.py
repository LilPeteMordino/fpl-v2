"""One function per FPL endpoint. Each validates its payload before returning it."""
from __future__ import annotations

from typing import Any

from engine.ingest.client import FplClient
from engine.ingest.validate import validate

PERSONAL_ENTRY_FIELDS = ("player_first_name", "player_last_name")
OVERALL_LEAGUE = 314


def _get(c: FplClient, name: str, path: str) -> Any:
    payload = c.get_json(path)
    validate(name, payload)
    return payload


def bootstrap(c: FplClient) -> dict:
    return _get(c, "bootstrap", "bootstrap-static/")


def fixtures(c: FplClient) -> list:
    return _get(c, "fixtures", "fixtures/")


def entry(c: FplClient, entry_id: int) -> dict:
    payload = _get(c, "entry", f"entry/{entry_id}/")
    return strip_personal(payload)


def strip_personal(entry_payload: dict) -> dict:
    """Drop the manager's real name; we only need team-level data."""
    return {k: v for k, v in entry_payload.items() if k not in PERSONAL_ENTRY_FIELDS}


def entry_history(c: FplClient, entry_id: int) -> dict:
    return _get(c, "history", f"entry/{entry_id}/history/")


def entry_transfers(c: FplClient, entry_id: int) -> list:
    return _get(c, "transfers", f"entry/{entry_id}/transfers/")


def entry_picks(c: FplClient, entry_id: int, gw: int) -> dict:
    return _get(c, "picks", f"entry/{entry_id}/event/{gw}/picks/")


def event_live(c: FplClient, gw: int) -> dict:
    return _get(c, "live", f"event/{gw}/live/")


def element_summary(c: FplClient, element_id: int) -> dict:
    return _get(c, "element_summary", f"element-summary/{element_id}/")


def league_standings(c: FplClient, league_id: int, page: int) -> dict:
    """One page (50 managers) of a classic league's standings; 314 is the overall league."""
    return _get(c, "standings", f"leagues-classic/{league_id}/standings/?page_standings={page}")
