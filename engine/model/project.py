"""The naive-but-strong baseline projector (brief section 3).

xPts(player, GW) = sum over his fixtures in the GW of
    appearance + E[min]/90 x per-90 rates x fixture adjustment  (+ clean sheet, conceded,
    saves, bonus, cards, DefCon), using FPL's scoring table.

Everything is computed from a HistoryView, so it cannot see the future.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from engine.model.config import ModelConfig
from engine.rules import SCORING, defcon_points
from engine.view import HistoryView

RATES = {"xg": "expected_goals", "xa": "expected_assists", "bonus": "bonus",
         "saves": "saves", "yc": "yellow_cards", "rc": "red_cards", "dc": "dc_hit"}
DEFAULT_BASE = (1.45, 1.15)  # league xG per match, home / away
# points by source, summed per (element, gw); they add up to xpts
PARTS = ("pts_app", "pts_att", "pts_cs", "pts_gc", "pts_saves", "pts_bonus", "pts_cards",
         "pts_dc")


def _add_dc(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    have = df["clearances_blocks_interceptions"].notna()
    df["dc_hit"] = np.where(
        have,
        defcon_points(df["position"], df["clearances_blocks_interceptions"].fillna(0),
                      df["tackles"].fillna(0), df["recoveries"].fillna(0)) / 2,
        np.nan)
    return df


def _rate_table(df: pd.DataFrame, by: str) -> pd.DataFrame:
    """Per-90 rate of each stat, plus minutes, grouped by `by`."""
    g = df.groupby(by)
    out = pd.DataFrame({"minutes": g["minutes"].sum()})
    for k, col in RATES.items():
        valid = df[col].notna()
        num = df[col].where(valid, 0).groupby(df[by]).sum()
        mins = df["minutes"].where(valid, 0).groupby(df[by]).sum()
        out[k] = (num / mins.replace(0, np.nan) * 90)
    return out


# ---------------------------------------------------------------- rates
def player_rates(view: HistoryView, roster: pd.DataFrame, cfg: ModelConfig) -> pd.DataFrame:
    past = _add_dc(view.past)
    played = past[past["minutes"] > 0]
    prior = _add_dc(view.prior) if view.prior is not None else None
    prior_played = prior[prior["minutes"] > 0] if prior is not None else None

    # positional means: this season if enough data, else last season
    pos_mean = _rate_table(played, "position") if len(played) else pd.DataFrame()
    if prior_played is not None:
        prev_pos = _rate_table(prior_played, "position")
        if pos_mean.empty or pos_mean["minutes"].min() < 9000:
            pos_mean = prev_pos.combine_first(pos_mean) if not pos_mean.empty else prev_pos
    pos_mean = pos_mean.reindex(["GK", "DEF", "MID", "FWD"]).fillna(0.0)
    r = roster[["element", "code", "position"]].set_index("element")
    base = pos_mean.loc[r["position"]].set_axis(r.index)[list(RATES)]

    k = cfg.rate_prior_minutes
    # player prior = last season (by code), shrunk to positional mean
    if prior_played is not None and len(prior_played):
        prev = _rate_table(prior_played, "code")
        pv = prev.reindex(r["code"]).set_axis(r.index)
        pm = pv["minutes"].fillna(0)
        for s in RATES:
            have = pv[s].notna()
            base[s] = np.where(have, (pv[s].fillna(0) * pm / 90 + base[s] * k / 90)
                               / ((pm + k) / 90), base[s])

    cur = _rate_table(played, "element").reindex(r.index) if len(played) else None
    recent = (played.sort_values(["gw", "kickoff_time"]).groupby("element")
              .tail(cfg.recent_apps))
    rec = _rate_table(recent, "element").reindex(r.index) if len(recent) else None
    out = pd.DataFrame(index=r.index)
    for s in RATES:
        if cur is None:
            out[s] = base[s]
            continue
        m = cur["minutes"].fillna(0)
        season = (cur[s].fillna(0) * m / 90 + base[s] * k / 90) / ((m + k) / 90)
        season = season.where(cur[s].notna() | (m == 0), base[s])
        mr = rec["minutes"].fillna(0)
        k2 = 180
        recent_r = (rec[s].fillna(0) * mr / 90 + season * k2 / 90) / ((mr + k2) / 90)
        out[s] = cfg.w_recent * recent_r + (1 - cfg.w_recent) * season
    out["season_minutes"] = cur["minutes"].fillna(0) if cur is not None else 0.0
    return out


# ---------------------------------------------------------------- minutes
def _price_start_prior(value: pd.Series, position: pd.Series) -> pd.Series:
    p = np.select([value >= 70, value >= 55], [0.75, 0.55], 0.3)
    return pd.Series(np.where(position == "GK", np.minimum(p, 0.5), p), index=value.index)


def minutes_model(view: HistoryView, roster: pd.DataFrame, cfg: ModelConfig) -> pd.DataFrame:
    r = roster.set_index("element")
    past = view.past
    # prior start rate: last season by code, else by price
    p0 = _price_start_prior(r["value"].astype(float), r["position"])
    if view.prior is not None and len(view.prior):
        pr = view.prior.groupby("code").agg(n=("starts", "size"), st=("starts", "mean"),
                                            mins=("minutes", "mean"))
        pr = pr[pr["n"] >= 5].reindex(r["code"]).set_axis(r.index)
        p0 = pr["st"].fillna(p0).clip(0.05, 0.95)

    out = pd.DataFrame(index=r.index)
    out["p0"] = p0
    w_n = cfg.minutes_window
    if len(past):
        tf = (past[["fixture", "team", "kickoff_time"]].drop_duplicates(["fixture", "team"])
              .sort_values("kickoff_time"))
        tf["rk"] = tf.groupby("team").cumcount(ascending=False)  # 0 = most recent
        tf = tf[tf["rk"] < w_n]
        pairs = r[["team"]].reset_index().merge(tf, on="team")
        rows = past[["element", "fixture", "minutes", "starts"]]
        pairs = pairs.merge(rows, on=["element", "fixture"], how="left")
        pairs = pairs[pairs["minutes"].notna()]  # not registered at the club -> ignore
        pairs["w"] = (w_n - pairs["rk"]).astype(float)
        pairs["sub"] = ((pairs["minutes"] > 0) & (pairs["starts"] == 0)).astype(float)
        g = pairs.groupby("element")
        sw = g["w"].sum()
        ws = (pairs["w"] * pairs["starts"]).groupby(pairs["element"]).sum()
        wsub = (pairs["w"] * pairs["sub"]).groupby(pairs["element"]).sum()
        st_rows = pairs[pairs["starts"] == 1]
        sub_rows = pairs[pairs["sub"] == 1]
        out["sw"] = sw.reindex(out.index).fillna(0)
        out["ws"] = ws.reindex(out.index).fillna(0)
        out["wsub"] = wsub.reindex(out.index).fillna(0)
        out["m_start_obs"] = st_rows.groupby("element")["minutes"].mean().reindex(out.index)
        out["n_start"] = st_rows.groupby("element").size().reindex(out.index).fillna(0)
        out["q60_obs"] = (st_rows["minutes"] >= 60).groupby(st_rows["element"]).mean() \
            .reindex(out.index)
        out["m_sub_obs"] = sub_rows.groupby("element")["minutes"].mean().reindex(out.index)
        last2 = (pairs.sort_values("rk").groupby("element").head(2)
                 .groupby("element").agg(n=("minutes", "size"), mx=("minutes", "max")))
        out["proxy_flag"] = ((last2["n"] == 2) & (last2["mx"] == 0)).reindex(out.index) \
            .fillna(False)
        season_rows = past.groupby("element")["starts"].agg(["size", "mean"]).reindex(out.index)
    else:
        for c in ("sw", "ws", "wsub", "n_start"):
            out[c] = 0.0
        for c in ("m_start_obs", "q60_obs", "m_sub_obs"):
            out[c] = np.nan
        out["proxy_flag"] = False
        season_rows = pd.DataFrame({"size": 0, "mean": np.nan}, index=out.index)

    k = 3.0
    out["p_start"] = (out["ws"] + out["p0"] * k) / (out["sw"] + k)
    out["p_sub"] = ((out["wsub"] + 0.1 * k) / (out["sw"] + k)).clip(upper=1 - out["p_start"])
    full = np.where(r["position"] == "GK", 90.0, 84.0)
    ns = out["n_start"]
    out["m_start"] = (out["m_start_obs"].fillna(0) * ns + full * 2) / (ns + 2)
    out["q60"] = (out["q60_obs"].fillna(0) * ns + 0.88 * 2) / (ns + 2)
    out["m_sub"] = out["m_sub_obs"].fillna(20.0).clip(5, 45)

    if not cfg.xmins:  # ablation: flat 90 x season start rate
        rate = season_rows["mean"].fillna(out["p0"])
        out["p_start"], out["p_sub"] = rate, 0.0
        out["m_start"], out["q60"] = 90.0, 1.0

    # availability from his own recent minutes; live flags are applied per match in project()
    factor = pd.Series(1.0, index=out.index)
    if cfg.availability == "proxy":
        factor = factor.where(~out["proxy_flag"].astype(bool), 0.0)
    out["avail"] = factor
    out["e_min"] = factor * (out["p_start"] * out["m_start"] + out["p_sub"] * out["m_sub"])
    out["p60"] = factor * out["p_start"] * out["q60"]
    out["p_play"] = factor * (out["p_start"] + out["p_sub"])
    return out[["p_start", "p_sub", "e_min", "p60", "p_play", "avail", "proxy_flag",
                "m_start", "q60"]]


# ---------------------------------------------------------------- teams
def team_strength(view: HistoryView, cfg: ModelConfig):
    past = view.past
    if not len(past):
        return {}, {}, DEFAULT_BASE
    per = (past.groupby(["fixture", "team", "was_home"], as_index=False)["expected_goals"]
           .sum().rename(columns={"expected_goals": "xg"}))
    opp = per[["fixture", "team", "xg"]].rename(columns={"team": "opp", "xg": "xga"})
    per = per.merge(opp, on="fixture")
    per = per[per["team"] != per["opp"]]
    n = len(per) / 2
    kb = 20
    home = per[per["was_home"]]["xg"]
    away = per[~per["was_home"]]["xg"]
    base_h = (home.sum() + DEFAULT_BASE[0] * kb) / (len(home) + kb)
    base_a = (away.sum() + DEFAULT_BASE[1] * kb) / (len(away) + kb)
    per["exp_for"] = np.where(per["was_home"], base_h, base_a)
    per["exp_against"] = np.where(per["was_home"], base_a, base_h)
    kt = cfg.team_prior_matches
    g = per.groupby("team")
    att = (g.apply(lambda d: (d["xg"] / d["exp_for"]).sum(), include_groups=False) + kt) / (
        g.size() + kt)
    dfn = (g.apply(lambda d: (d["xga"] / d["exp_against"]).sum(), include_groups=False) + kt) / (
        g.size() + kt)
    return att.to_dict(), dfn.to_dict(), (base_h, base_a)


def _e_half_floor(lam: np.ndarray) -> np.ndarray:
    """E[floor(G/2)] for G ~ Poisson(lam)."""
    ks = np.arange(0, 13)
    pmf = np.exp(-lam[:, None]) * lam[:, None] ** ks / np.array([math.factorial(k) for k in ks])
    return (pmf * (ks // 2)).sum(axis=1)


# ---------------------------------------------------------------- project
def project(view: HistoryView, gws, cfg: ModelConfig | None = None,
            availability: pd.DataFrame | None = None) -> pd.DataFrame:
    """Expected points for every rostered player for each GW in `gws`.

    availability (cfg.availability "given" only): chance of playing per match, from
    engine.model.availability.fixture_availability; a match not listed is 100%. It scales the
    minutes model, except for the user's override, which sets the chance he plays outright:
    after a long absence the model alone expects almost no minutes.
    Returns columns: element, gw, xpts, xmins, n_fix, p_start, avail, avail_note, why, PARTS.
    """
    cfg = cfg or ModelConfig()
    gws = list(gws)
    roster = view.roster()
    rates = player_rates(view, roster, cfg)
    mins = minutes_model(view, roster, cfg)
    att, dfn, (base_h, base_a) = team_strength(view, cfg)
    base_mean = (base_h + base_a) / 2

    sched = view.schedule(gws)
    home = sched.rename(columns={"team_h": "team", "team_a": "opp"}).assign(home=True)
    away = sched.rename(columns={"team_a": "team", "team_h": "opp"}).assign(home=False)
    tf = pd.concat([home, away])[["fixture", "gw", "team", "opp", "home"]]
    pf = roster[["element", "position", "team"]].merge(tf, on="team")

    a_t = pf["team"].map(att).fillna(1.0).to_numpy()
    d_t = pf["team"].map(dfn).fillna(1.0).to_numpy()
    a_o = pf["opp"].map(att).fillna(1.0).to_numpy()
    d_o = pf["opp"].map(dfn).fillna(1.0).to_numpy()
    side_for = np.where(pf["home"], base_h, base_a)
    side_against = np.where(pf["home"], base_a, base_h)
    if cfg.fixture_adj:
        lam_for = side_for * a_t * d_o
        lam_against = side_against * a_o * d_t
    else:
        lam_for = base_mean * a_t
        lam_against = base_mean * d_t
    mult = lam_for / (base_mean * a_t)

    e = pf["element"]
    rr = rates.reindex(e)
    mm = mins.reindex(e)
    pos = pf["position"].to_numpy()
    given = cfg.availability == "given"
    fac = np.ones(len(pf))
    pf["note"] = ""
    if given and availability is not None and len(availability):
        a = pf[["element", "fixture"]].merge(
            availability.drop_duplicates(["element", "fixture"], keep="last"),
            on=["element", "fixture"], how="left")
        fac = a["factor"].astype(float).fillna(1.0).to_numpy()
        pf["note"] = a["note"].fillna("").to_numpy()
    pf["factor"] = fac
    e_min, p60, pplay = (fac * mm[c].to_numpy() for c in ("e_min", "p60", "p_play"))
    if given and availability is not None and len(availability):
        told = a["override"].eq(True).to_numpy()
        scale = fac / np.maximum(mm["p_play"].to_numpy(), 1e-6)
        gk = pos == "GK"                             # a keeper who plays, starts
        e_min = np.where(told, np.where(gk, fac * mm["m_start"], scale * mm["e_min"]), e_min)
        p60 = np.where(told, np.where(gk, fac * mm["q60"], scale * mm["p60"]), p60)
        pplay = np.where(told, fac, pplay)
    m90 = e_min / 90

    zero = np.zeros(len(pf))
    goal_pts = pd.Series(pos).map(SCORING["goals_scored"]).to_numpy()
    cs_pts = pd.Series(pos).map(SCORING["clean_sheets"]).to_numpy()
    gc_pts = pd.Series(pos).map(SCORING["goals_conceded_per_2"]).to_numpy()
    parts = {
        "pts_app": 2 * p60 + 1 * np.clip(pplay - p60, 0, None),
        "pts_att": (rr["xg"].to_numpy() * goal_pts + rr["xa"].to_numpy() * SCORING["assists"])
        * m90 * mult,
        "pts_cs": p60 * np.exp(-lam_against) * cs_pts,
        "pts_gc": gc_pts * _e_half_floor(lam_against) * m90,
        "pts_saves": np.where(pos == "GK", rr["saves"].to_numpy() / 3, 0) * m90,
        "pts_bonus": rr["bonus"].to_numpy() * m90,
        "pts_cards": (rr["yc"].to_numpy() * SCORING["yellow_cards"]
                      + rr["rc"].to_numpy() * SCORING["red_cards"]) * m90,
        "pts_dc": zero,
    }
    if view.rules.defcon and cfg.defcon:
        dc_pts = pd.Series(pos).map(SCORING["defensive_contribution"]).to_numpy()
        parts["pts_dc"] = np.nan_to_num(rr["dc"].to_numpy()) * dc_pts * m90
    # as before: a player whose total is undefined (missing rates) projects 0 overall
    bad = ~np.isfinite(sum(np.asarray(parts[k], dtype=float) for k in PARTS))
    parts = {k: np.where(bad, 0.0, np.asarray(v, dtype=float)) for k, v in parts.items()}
    pts = sum(parts[k] for k in PARTS)
    pf = pf.assign(xpts=pts, xmins=m90 * 90, **parts)

    per_gw = pf.groupby(["element", "gw"], as_index=False).agg(
        xpts=("xpts", "sum"), xmins=("xmins", "sum"), n_fix=("fixture", "size"),
        factor=("factor", "mean"),
        **{k: (k, "sum") for k in PARTS})
    grid = pd.MultiIndex.from_product([roster["element"], gws], names=["element", "gw"])
    out = per_gw.set_index(["element", "gw"]).reindex(grid).reset_index()
    out[["xpts", "xmins", *PARTS]] = out[["xpts", "xmins", *PARTS]].fillna(0.0)
    out["n_fix"] = out["n_fix"].fillna(0).astype(int)
    m = mins.reindex(out["element"])
    out["p_start"] = m["p_start"].to_numpy()
    out["avail"] = out.pop("factor").fillna(1.0) if given else m["avail"].to_numpy()
    out = out.drop(columns="factor", errors="ignore")
    said = pf[pf["note"] != ""].groupby(["element", "gw"])["note"].agg(
        lambda n: "; ".join(dict.fromkeys(n)))
    out["avail_note"] = [said.get(k, "") for k in zip(out["element"], out["gw"])] \
        if len(said) else ""
    out["why"] = _why(out, m)
    return out


def _why(out: pd.DataFrame, m: pd.DataFrame) -> list[str]:
    reasons = []
    for n_fix, xmins, avail, note, flag in zip(out["n_fix"], out["xmins"], out["avail"],
                                               out["avail_note"], m["proxy_flag"]):
        parts = []
        if n_fix == 0:
            parts.append("blank GW")
        elif n_fix > 1:
            parts.append(f"{n_fix} fixtures")
        if note:
            parts.append(note)
        elif avail == 0:
            parts.append("0 min in last 2 matches: treated as out" if flag else "flagged out")
        elif avail < 1:
            parts.append(f"{avail:.0%} chance of playing")
        parts.append(f"xMins {xmins:.0f}")
        reasons.append("; ".join(parts))
    return reasons
