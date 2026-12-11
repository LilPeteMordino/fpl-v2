"""Small SVG charts drawn on the server (Step 6). No scripts.

st.html strips inline <svg>, so charts are <img> tags with the SVG as a data URI; colours
are literal because an image can't see the page's CSS."""
from __future__ import annotations

import base64
import math
from html import escape

ACCENT = "#C8F25A"


def as_img(svg: str, cls: str, alt: str, w: int | None = None, h: int | None = None) -> str:
    data = base64.b64encode(svg.encode("utf-8")).decode("ascii")
    size = f' width="{w}" height="{h}"' if w else ""
    return f'<img class="{cls}" alt="{alt}" src="data:image/svg+xml;base64,{data}"{size}>'


def sparkline(values: list[float], w: int = 64, h: int = 18) -> str:
    vals = [float(v) for v in values if v is not None]
    line = ""
    if len(vals) >= 2:
        lo, hi = min(vals), max(vals)
        span = (hi - lo) or 1.0
        step = (w - 4) / (len(vals) - 1)
        pts = " ".join(f"{2 + i * step:.1f},{h - 2 - (v - lo) / span * (h - 4):.1f}"
                       for i, v in enumerate(vals))
        line = f'<polyline points="{pts}" fill="none" stroke="{ACCENT}" stroke-width="1.5"/>'
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
           f'viewBox="0 0 {w} {h}">{line}</svg>')
    alt = "last games: " + ", ".join(f"{v:g}" for v in vals) if vals else "no games"
    return as_img(svg, "spark", alt, w, h)


# You and the model carry colour; everything else is grey context, told apart by its label
# and dash. Lime/blue checked for colour-blind separation and contrast on the card.
STYLES = {"You": (ACCENT, 2.5, ""), "Model": ("#5B9BFF", 2.5, "")}
CONTEXT = [("#7A849E", 1.5, "1 3"), ("#7A849E", 1.5, "6 4"), ("#7A849E", 1.5, "2 2 6 2")]
INK, GRID = "#C9D1E3", "#232C45"


def _ticks(lo: float, hi: float) -> list[float]:
    span = (hi - lo) or 1.0
    raw = span / 4
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)
    t, out = math.ceil(lo / step) * step, []
    while t <= hi + 1e-9:
        out.append(round(t, 6))
        t += step
    return out


def line_chart(series: dict[str, list], gws: list[int], shade_until: int | None, w: int = 720,
               h: int = 260, fmt=lambda v: f"{v:g}", invert: bool = False,
               alt: str = "Line chart") -> str:
    """Lines over gameweeks, labelled at their ends; None breaks a line. GWs up to
    shade_until are shaded and marked as replayed. invert: smaller values at the top."""
    vals = [float(v) for s in series.values() for v in s if v is not None]
    if not vals or not gws:
        return ""
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.06 or 1.0
    lo, hi = lo - pad, hi + pad
    left, right, top, bottom = 46, 8 + 6.6 * max(len(n) for n in series), 22, 24
    pw, ph = w - left - right, h - top - bottom
    slot = pw / len(gws)
    x = lambda i: left + slot * (i + 0.5)  # noqa: E731
    y = lambda v: top + ((v - lo) if invert else (hi - v)) / (hi - lo) * ph  # noqa: E731
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
           f'viewBox="0 0 {w} {h}" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="11">']
    n_shade = sum(1 for g in gws if shade_until is not None and g <= shade_until)
    if n_shade:
        out.append(f'<rect x="{left}" y="{top}" width="{slot * n_shade:.1f}" height="{ph}" '
                   f'fill="#1B2440"/><text x="{left + 6}" y="{top - 8}" fill="{INK}">replay</text>')
    for t in _ticks(lo, hi):
        out.append(f'<line x1="{left}" x2="{left + pw:.1f}" y1="{y(t):.1f}" y2="{y(t):.1f}" '
                   f'stroke="{GRID}"/><text x="{left - 6}" y="{y(t) + 4:.1f}" fill="#9BA5BD" '
                   f'text-anchor="end">{escape(fmt(t))}</text>')
    every = max(1, math.ceil(len(gws) / (pw / 34)))
    for i, g in enumerate(gws):
        if i % every == 0:
            out.append(f'<text x="{x(i):.1f}" y="{h - 8}" fill="#9BA5BD" '
                       f'text-anchor="middle">{g}</text>')
    labels, grey = [], 0
    for name, s in series.items():
        if name in STYLES:
            col, sw, dash = STYLES[name]
        else:
            col, sw, dash = CONTEXT[grey % len(CONTEXT)]
            grey += 1
        runs, run = [], []
        for i, v in enumerate(s):
            if v is None:
                runs.append(run)
                run = []
            else:
                run.append((x(i), y(float(v))))
        runs = [r for r in runs + [run] if r]
        d = f' stroke-dasharray="{dash}"' if dash else ""
        for r in runs:
            if len(r) > 1:
                pts = " ".join(f"{a:.1f},{b:.1f}" for a, b in r)
                out.append(f'<polyline points="{pts}" fill="none" stroke="{col}" '
                           f'stroke-width="{sw}" stroke-linejoin="round"{d}/>')
        if runs:
            ex, ey = runs[-1][-1]
            out.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="{4 if name in STYLES else 2.5}" '
                       f'fill="{col}" stroke="#141B2E" stroke-width="1.5"/>')
            labels.append([ey, name, col, ex])
    labels.sort()
    for a, b in zip(labels, labels[1:]):              # keep end labels from overlapping
        b[0] = max(b[0], a[0] + 14)
    over = labels[-1][0] - (h - bottom) if labels else 0
    for lab in labels:
        ly = lab[0] - max(over, 0)
        weight = ' font-weight="600"' if lab[1] in STYLES else ""
        out.append(f'<text x="{lab[3] + 9:.1f}" y="{ly + 4:.1f}" fill="{INK}"{weight}>'
                   f'{escape(lab[1])}</text>')
    return as_img("".join(out) + "</svg>", "chart", escape(alt), w, h)
