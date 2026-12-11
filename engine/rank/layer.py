"""Assemble the Decision Screen's rank block (Step 4) from the newest ownership sample.

Returns None when there is no usable sample (none yet, or older than the previous GW):
the screen then shows the Step 3 captain card."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from engine.gameweeks import parse_time
from engine.rank.differentials import POS, find_differentials
from engine.rank.eo import estimate_eo, predicted_captains, usable_picks
from engine.rank.points import load_points_table
from engine.rank.sim import pick_protect_chase, simulate_rank
from engine.store.snapshots import format_ts, latest_table, load_table, read_manifest

N_DRAWS = 5000


def _newest_sample(root: Path, season: str) -> tuple[int, dict] | None:
    metas = list((Path(root) / "ownership" / season).glob("gw*_meta.json"))
    if not metas:
        return None
    path = max(metas, key=lambda p: int(p.name[2:].split("_")[0]))
    return int(path.name[2:].split("_")[0]), json.loads(path.read_text(encoding="utf-8"))


def _own(players: pd.DataFrame) -> dict[int, float]:
    s = pd.to_numeric(players["selected_by_percent"], errors="coerce").fillna(0.0) / 100.0
    return dict(zip(players["id"].astype(int), s))


def _own_then(root: Path, season: str, events: pd.DataFrame, gw: int) -> dict[int, float]:
    snaps = load_table(root, "players", season)
    dl = events.loc[events["id"] == gw, "deadline_time"]
    if snaps.empty or dl.empty:
        return {}
    cut = format_ts(parse_time(str(dl.iloc[0])))
    before = snaps[snaps["snapshot_ts"] <= cut]
    if before.empty:
        return {}
    return _own(before[before["snapshot_ts"] == before["snapshot_ts"].max()])


def _field_gw_points(root: Path, season: str, picks: pd.DataFrame, gw: int) -> dict[int, float]:
    live = load_table(root, "live", season)
    if live.empty:
        return {}
    live = live[live["event"] == gw]
    if live.empty:
        return {}
    pts = live[live["snapshot_ts"] == live["snapshot_ts"].max()].set_index("element")["total_points"]
    s = picks.assign(p=picks["element"].map(pts).fillna(0) * picks["multiplier"])
    return s.groupby("idx")["p"].sum().to_dict()


def my_total_at(hist: pd.DataFrame, n: int, have_live: bool) -> int:
    """Your total at the same point as the field's: after GW n when the field's GW n points
    are known (post_gw live table), otherwise after GW n-1 (daily snapshots during GW n
    already include your partial GW n score)."""
    want = n if have_live else n - 1
    rows = hist[hist["event"] <= want].sort_values("event") if len(hist) else hist
    return int(rows["total_points"].iat[-1]) if len(rows) else 0


def _pct(v) -> float | None:
    return None if v is None or pd.isna(v) else round(100.0 * float(v), 1)


def rank_context(root: Path, rec, now: datetime) -> dict | None:
    root = Path(root)
    season = read_manifest(root)[-1].season
    found = _newest_sample(root, season)
    if found is None:
        return None
    n, meta = found
    if n < rec.gw - 1:
        return None
    d = root / "ownership" / season
    sampled = pd.read_parquet(d / f"gw{n}.parquet")
    picks = usable_picks(sampled)
    players = latest_table(root, "players")
    events = latest_table(root, "events")
    proj = rec.projections.drop_duplicates(["element", "gw"])
    now_p = proj[proj["gw"] == rec.gw].set_index("element")
    xpts = now_p["xpts"].astype(float).to_dict()

    eo = estimate_eo(picks, _own_then(root, season, events, n), _own(players), xpts)
    by = {g: t.set_index("element") for g, t in eo.groupby("group")}

    def get(group, e, col):
        t = by.get(group)
        return None if t is None or e not in t.index else t.at[e, col]

    elements = set(eo["element"].astype(int)) | set(rec.squad)
    eo_out = {int(e): {"near": _pct(get("near", e, "eo")), "top": _pct(get("top", e, "eo"))}
              for e in elements}

    near = picks[picks["group"] == "near"]
    captain = None
    differentials: list = []
    if len(near) and "near" in by:
        caps = predicted_captains(near, xpts)
        field_captain = dict(zip(caps["idx"].astype(int), caps["element"].astype(int)))
        gw_pts = _field_gw_points(root, season, near, n)
        totals = near.drop_duplicates("idx").set_index("idx")["total"]
        field_total = {int(i): float(t) + gw_pts.get(i, 0.0) for i, t in totals.items()}
        hist = latest_table(root, "my_gw_history")
        my_total = my_total_at(hist, n, have_live=bool(gw_pts))
        g = meta["groups"]["near"]
        scale = g["band_managers"] / max(1, g["n"])
        pl = players.drop_duplicates("id").set_index("id")
        info = pd.DataFrame({"element": pl.index.astype(int),
                             "position": pl["element_type"].map(POS).to_numpy()})
        info["xpts"] = info["element"].map(xpts).fillna(0.0)
        info["unavailable"] = info["element"].map(now_p["xmins"]).fillna(0.0) <= 0
        table = load_points_table()
        sim = simulate_rank(list(rec.xi), list(rec.xi), my_total, near, field_captain,
                            field_total, info, table, scale, N_DRAWS, seed=rec.gw)
        pc = pick_protect_chase(sim, xpts)
        s = sim.set_index("element")

        def block(e):
            if e is None:
                return None
            return {"id": int(e), "xpts": round(float(xpts.get(e, 0.0)), 2),
                    "eo_near": eo_out[e]["near"], "eo_top": eo_out[e]["top"],
                    "captain_eo_near": _pct(get("near", e, "captain")),
                    "captain_eo_top": _pct(get("top", e, "captain")),
                    "rank_mean": s.at[e, "mean"], "rank_p10": s.at[e, "p10"],
                    "rank_p90": s.at[e, "p90"]}

        captain = {"protect": block(pc["protect"]), "chase": block(pc["chase"]),
                   "recommended": pc["recommended"]}
        bank_after = rec.bank + sum(int(pl.at[e, "now_cost"]) for e in rec.outs if e in pl.index) \
            - sum(int(pl.at[e, "now_cost"]) for e in rec.ins if e in pl.index)
        eo_near_share = {int(e): float(v) for e, v in by["near"]["eo"].items()}
        differentials = find_differentials(proj, players, list(rec.squad), bank_after,
                                           eo_near_share, table, rec.gw)

    return {"sample": {"gw": n, "n_near": meta["groups"].get("near", {}).get("n", 0),
                       "n_top": meta["groups"].get("top", {}).get("n", 0),
                       "taken_at": meta["taken_at"],
                       "captain_hit_rate": meta.get("captain_hit_rate")},
            "eo": eo_out, "captain": captain, "differentials": differentials}
