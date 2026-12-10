"""Decision payload -> one HTML page in the Floodlight look (Step 3). Pure."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

HERE = Path(__file__).resolve().parent
STALE_HOURS = 26                   # engine.freshness.MAX_AGE_H
POS_ORDER = ["GK", "DEF", "MID", "FWD"]
_env = Environment(loader=FileSystemLoader(HERE / "templates"),
                   autoescape=select_autoescape(["html", "j2"]), trim_blocks=True,
                   lstrip_blocks=True)
_css = (HERE / "static" / "floodlight.css").read_text(encoding="utf-8")


def _tz():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("Europe/London")
    except Exception:  # noqa: BLE001 - no tz database (e.g. bare Windows): show UTC
        return timezone.utc


def _parse(ts: str) -> datetime:
    if "T" in ts and "-" not in ts:            # snapshot ts: 20261210T1025Z
        return datetime.strptime(ts, "%Y%m%dT%H%MZ").replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _fmt(dt: datetime) -> str:
    d = dt.astimezone(_tz())
    return f"{d:%a} {d.day} {d:%b}, {d:%H:%M}"


def countdown(deadline_iso: str, now: datetime) -> str:
    secs = int((_parse(deadline_iso) - now).total_seconds())
    if secs <= 0:
        return "passed"
    d, rem = divmod(secs // 60, 1440)
    h, m = divmod(rem, 60)
    return " ".join(f"{v}{u}" for v, u in ((d, "d"), (h, "h"), (m, "m")) if v or u == "m"
                    ) if d or h else f"{m}m"


def money(tenths: int) -> str:
    return f"£{tenths / 10:.1f}m"


def render(payload: dict, freshness: dict, now: datetime, live_computed: bool = False) -> str:
    p = payload
    s = p["summary"]
    first, _, rest = s["headline"].partition(". ")
    age = freshness.get("age_hours")
    passed = _parse(p["meta"]["deadline"]) <= now
    lines = [[x for x in p["xi"] if x["pos"] == pos] for pos in POS_ORDER]
    cap_detail = next((x["why"] for x in p["xi"] if x["id"] == p["captain"]["id"]), "")
    return _env.get_template("decision.html.j2").render(
        p=p, css=_css, money=money, live_computed=live_computed,
        head1=first + ".", head2=rest,
        count=countdown(p["meta"]["deadline"], now) if not passed else "deadline passed",
        passed=passed, stale=age is not None and age > STALE_HOURS,
        age=f"{age:.0f}" if age is not None else "?",
        data_txt=_fmt(_parse(p["meta"]["snapshot_ts"])),
        deadline_txt=_fmt(_parse(p["meta"]["deadline"])),
        ft_left=max(s["ft_before"] - s["n_transfers"], 0), bank=money(s["bank_after"]),
        lines=[ln for ln in lines if ln], bench_labels=["GK", "1st", "2nd", "3rd"],
        cap_detail=cap_detail)
