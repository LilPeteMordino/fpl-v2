"""Live recommendation for the next deadline from our own snapshots (same model code as
the backtest). Used by jobs.predict now and the Decision Screen in Step 3."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import pandas as pd

from engine.gameweeks import next_deadline_event
from engine.history import load_season, previous_season
from engine.history.canonical import POSITIONS
from engine.model.config import ModelConfig
from engine.model.availability import fixture_availability
from engine.model.project import project
from engine.opt.milp import TransferPolicy, best_transfers, pick_lineup
from engine.made import apply_made
from engine.overrides import load_overrides, load_transfers, overrides_path
from engine.rules import rules_for
from engine.sim.squad import free_transfers_after_chip, roll_free_transfers
from engine.store.snapshots import latest_table, read_manifest
from engine.view import HistoryView


@dataclass
class LiveRecommendation:
    gw: int
    projections: pd.DataFrame      # element, gw, xpts, xmins, why (+ web_name)
    squad: list
    outs: list
    ins: list
    hits: int
    gain: float                    # objective gain vs doing nothing (look-ahead, decayed)
    xi: list
    bench: list
    captain: int
    vice: int
    free_transfers: int
    bank: int
    notes: list
    overrides: list = field(default_factory=list)          # engine.overrides.Override
    override_problems: list = field(default_factory=list)
    made: list = field(default_factory=list)               # (out, in) already made
    made_hits: int = 0


def estimate_free_transfers(gw_history: pd.DataFrame, chips: pd.DataFrame, season: str,
                            next_gw: int) -> int:
    """Rebuild banked FTs from the public history. A Wildcard or Free Hit week keeps the bank
    as it was, with no +1 for that week (the same rule the backtest uses)."""
    rules = rules_for(season)
    chip_by_gw = dict(zip(chips.get("event", []), chips.get("name", [])))
    ft = 0
    for gw in range(1, next_gw):
        row = gw_history[gw_history["event"] == gw]
        made = int(row["event_transfers"].iloc[0]) if len(row) else 0
        if gw > 1 and chip_by_gw.get(gw) in ("wildcard", "freehit"):
            ft = free_transfers_after_chip(ft, rules, gw + 1)
            continue
        left = max(ft - made, 0) if gw > 1 else 0
        ft = roll_free_transfers(left, rules, gw + 1)
    return ft


@dataclass
class LiveInputs:
    """Everything the live recommendation reads, loaded once (also used by the chip planner)."""
    gw: int
    season: str
    rules: object
    players: pd.DataFrame
    roster: pd.DataFrame
    cands: pd.DataFrame            # element, position, team, cost
    pos: dict
    team: dict
    prices: dict
    squad: list
    bank: int
    ft: int
    notes: list
    view: HistoryView
    avail: pd.DataFrame            # chance of playing per match (model/availability.py)
    overrides: list = field(default_factory=list)
    override_problems: list = field(default_factory=list)
    made: list = field(default_factory=list)       # (out, in) already made, from overrides.toml
    made_hits: int = 0


def load_inputs(data_root: Path, now) -> LiveInputs:
    root = Path(data_root)
    players = latest_table(root, "players")
    events = latest_table(root, "events")
    nxt = next_deadline_event(now, events.to_dict("records"))
    gw = int(nxt["id"])
    snap = read_manifest(root)[-1]
    season = snap.season
    data = load_season(season, str(root))
    prior = load_season(previous_season(season))
    roster = players.rename(columns={"id": "element", "now_cost": "value"}).assign(
        position=lambda d: d["element_type"].map(POSITIONS))
    view = HistoryView.build(data, gw, prior, roster=roster)
    picks = latest_table(root, "my_picks")
    hist = latest_table(root, "my_gw_history")
    chips = latest_table(root, "my_chips")
    notes = ["sell prices approximated by current price (FPL only exposes them when logged in)"]
    squad = picks["element"].tolist()
    prices = dict(zip(roster["element"], roster["value"].astype(int)))
    bank = int(hist.sort_values("event")["bank"].iloc[-1])
    ft = estimate_free_transfers(hist, chips, season, gw)
    if picks["active_chip"].iloc[0] == "freehit":
        notes.append("last GW was a Free Hit: picks shown are the Free Hit team, not yours")
    cands = roster.rename(columns={"value": "cost"})[["element", "position", "team", "cost"]]
    pos = dict(zip(roster["element"], roster["position"]))
    team = dict(zip(roster["element"], roster["team"]))
    asof = datetime.strptime(snap.ts, "%Y%m%dT%H%MZ").date()
    teams = latest_table(root, "teams")
    mine, problems = load_overrides(overrides_path(root), players, teams, gw)
    entries, tr_problems = load_transfers(overrides_path(root), players, teams, gw)
    made = apply_made(squad, bank, ft, entries, players, rules_for(season))
    squad, bank, ft = made.squad, made.bank, made.ft
    problems = problems + tr_problems + made.problems
    avail = fixture_availability(players, view.schedule(range(gw, 39)),
                                 int(snap.next_gw or gw), asof, mine)
    return LiveInputs(gw, season, rules_for(season), players, roster, cands, pos, team, prices,
                      squad, bank, ft, notes, view, avail, mine, problems, made.moves,
                      made.hits)


def project_gws(inp: LiveInputs, cfg: ModelConfig, gws: list[int]) -> pd.DataFrame:
    proj = project(inp.view, gws, cfg.with_(availability="given"), availability=inp.avail)
    proj["web_name"] = proj["element"].map(inp.players.set_index("id")["web_name"])
    return proj


def recommend(data_root: Path, now, cfg: ModelConfig, policy: TransferPolicy,
              inp: LiveInputs | None = None) -> LiveRecommendation:
    """inp: reuse inputs already loaded from this snapshot."""
    inp = inp or load_inputs(data_root, now)
    gw = inp.gw
    gws = [g for g in range(gw, gw + max(1, policy.horizon)) if g <= 38]
    proj = project_gws(inp, cfg, gws)
    X = proj.pivot(index="element", columns="gw", values="xpts").reindex(columns=gws)
    squad = inp.squad
    sv = {e: inp.prices.get(e, 0) for e in squad}
    plan = best_transfers(inp.cands, X, {e: sv[e] for e in squad}, sv, inp.bank, inp.ft,
                          inp.rules, policy)
    new_squad = [e for e in squad if e not in plan.outs] + plan.ins
    xi, bench, cap, vice = pick_lineup(new_squad, X[gw].to_dict(), inp.pos)
    return LiveRecommendation(gw, proj, new_squad, plan.outs, plan.ins, plan.hits,
                              plan.objective - plan.baseline, xi, bench, cap, vice, inp.ft,
                              inp.bank, list(inp.notes), list(inp.overrides),
                              list(inp.override_problems), list(inp.made), inp.made_hits)
