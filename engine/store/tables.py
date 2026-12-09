"""Turn raw API payloads into tidy DataFrames.

Nested values (dicts/lists) are stored as JSON strings so every table is flat and
parquet-friendly. Numeric strings the API sends (e.g. "12.3" for selected_by_percent,
expected_goals) are cast to float.
"""
from __future__ import annotations

import json
from typing import Any, Iterable

import pandas as pd

TEXT_COLUMNS = {
    "news", "web_name", "first_name", "second_name", "known_name", "status", "photo",
    "birth_date", "team_join_date", "news_added", "name", "short_name", "deadline_time",
    "release_time", "kickoff_time", "provisional_start_time", "time", "active_chip",
    "chip_type", "scout_news_link", "opta_code", "joined_time", "link_url",
    "corners_and_indirect_freekicks_text", "direct_freekicks_text", "penalties_text",
    "price_change_locked_until", "modified", "season_name",
}


def _cell(v: Any) -> Any:
    return json.dumps(v, separators=(",", ":")) if isinstance(v, (dict, list)) else v


def frame(records: Iterable[dict]) -> pd.DataFrame:
    df = pd.DataFrame([{k: _cell(v) for k, v in r.items()} for r in records])
    for col in df.columns:
        is_text = df[col].dtype == object or pd.api.types.is_string_dtype(df[col])
        if col in TEXT_COLUMNS or not is_text:
            continue
        non_null = df[col].dropna()
        if non_null.empty or not all(isinstance(x, str) for x in non_null):
            continue
        try:
            df[col] = pd.to_numeric(df[col])
        except (ValueError, TypeError):
            pass
    return df


def season_label(bootstrap: dict) -> str:
    first = min(bootstrap["events"], key=lambda e: e["id"])
    y = int(first["deadline_time"][:4])
    return f"{y}-{(y + 1) % 100:02d}"


def current_event(bootstrap: dict) -> dict | None:
    return next((e for e in bootstrap["events"] if e["is_current"]), None)


def next_event(bootstrap: dict) -> dict | None:
    return next((e for e in bootstrap["events"] if e["is_next"]), None)


def team_fixture_counts(fixtures: pd.DataFrame) -> pd.DataFrame:
    """Fixtures per team per gameweek: 2 = double, 0 = blank (teams absent from a GW)."""
    f = fixtures.dropna(subset=["event"])
    long = pd.concat([
        f[["event", "team_h"]].rename(columns={"team_h": "team"}),
        f[["event", "team_a"]].rename(columns={"team_a": "team"}),
    ])
    counts = long.groupby(["team", "event"]).size().unstack(fill_value=0)
    all_events = range(1, int(f["event"].max()) + 1)
    counts = counts.reindex(columns=all_events, fill_value=0)
    out = counts.stack().rename("n_fixtures").reset_index()
    out["event"] = out["event"].astype(int)
    out["team"] = out["team"].astype(int)
    return out


def build_tables(payloads: dict[str, Any]) -> dict[str, pd.DataFrame]:
    """Build every table whose source payload is present.

    payloads keys: bootstrap, fixtures, entry, history, transfers, picks (+ picks_gw),
    live (+ live_gw), element_summaries (dict id -> payload).
    """
    t: dict[str, pd.DataFrame] = {}
    if (b := payloads.get("bootstrap")) is not None:
        t["players"] = frame(b["elements"])
        t["teams"] = frame(b["teams"])
        t["events"] = frame(b["events"])
        t["chips"] = frame(b["chips"])
        t["element_types"] = frame(b["element_types"])
    if (f := payloads.get("fixtures")) is not None:
        t["fixtures"] = frame(f)
    if (e := payloads.get("entry")) is not None:
        t["my_entry"] = frame([e])
    if (h := payloads.get("history")) is not None:
        t["my_gw_history"] = frame(h["current"])
        t["my_chips"] = frame(h["chips"]) if h["chips"] else pd.DataFrame(
            columns=["name", "time", "event"])
        t["my_past_seasons"] = frame(h["past"]) if h["past"] else pd.DataFrame(
            columns=["season_name", "total_points", "rank"])
    if (tr := payloads.get("transfers")) is not None:
        t["my_transfers"] = frame(tr) if tr else pd.DataFrame(
            columns=["element_in", "element_in_cost", "element_out", "element_out_cost",
                     "entry", "event", "time"])
    if (p := payloads.get("picks")) is not None:
        picks = frame(p["picks"])
        picks.insert(0, "event", payloads["picks_gw"])
        picks["active_chip"] = p["active_chip"]
        t["my_picks"] = picks
    if (lv := payloads.get("live")) is not None:
        rows = [{"event": payloads["live_gw"], "element": el["id"], **el["stats"],
                 "explain": el.get("explain")} for el in lv["elements"]]
        t["live"] = frame(rows)
    if (es := payloads.get("element_summaries")) is not None:
        rows = [r for s in es.values() for r in s["history"]]
        t["element_history"] = frame(rows)
    return t
