"""Chip plan -> the Chips page HTML in the Floodlight look (Step 5). Pure."""
from __future__ import annotations

from datetime import datetime

from app.render import _css, _env, _fmt, _parse

ORDER = ("wildcard", "freehit", "bboost", "3xc")
NAMES = {"wildcard": "Wildcard", "freehit": "Free Hit", "bboost": "Bench Boost",
         "3xc": "Triple Captain"}


def _signed(v) -> str:
    return "–" if v is None else f"{float(v):+.1f}"


def _calendar(plan: dict) -> tuple[list, list]:
    weeks = plan.get("weeks") or []
    cols = [c for c in ORDER if any(c in w["values"] for w in weeks)]
    top = {c: max([w["values"][c] for w in weeks if w["values"].get(c) is not None] + [0])
           for c in cols}
    rows = []
    for w in weeks:
        cells = []
        for c in cols:
            v = w["values"].get(c)
            a = (max(v, 0) / top[c]) if (v is not None and top[c] > 0) else 0
            cells.append({"chip": c, "v": v, "txt": "" if v is None else _signed(v),
                          "rank": w["top"].get(c), "alpha": round(0.08 + 0.55 * a, 2)
                          if v is not None and v > 0 else 0})
        rows.append({**w, "cells": cells})
    return cols, rows


def _chips(plan: dict) -> list:
    out = {}
    for c in plan.get("chips") or []:
        out.setdefault(c["chip"], []).append(c)
    return [{"chip": c, "name": NAMES.get(c, c), "wins": out[c]} for c in ORDER if c in out]


def render_chips(plan: dict | None, status: str, now: datetime) -> str:
    made = _fmt(_parse(plan["meta"]["created_at"])) if plan else None
    cols, rows = _calendar(plan) if plan else ([], [])
    left = {c["chip"] for c in (plan or {}).get("chips") or []
            if c["used_gw"] is None and c["window"][1] >= plan["meta"]["gw"]}
    return _env.get_template("chips.html.j2").render(
        plan=plan, status=status, made=made, css=_css, cols=cols, rows=rows, names=NAMES,
        chips=_chips(plan) if plan else [], held=bool(left), fh_left="freehit" in left, signed=_signed)


def render_whatif(plan: dict, chip: str, gw: int) -> str:
    cell = (plan.get("whatif") or {}).get(chip, {}).get(str(gw))
    return _env.get_template("whatif.html.j2").render(
        css=_css, cell=cell, chip=chip, gw=gw, names=NAMES, signed=_signed)
