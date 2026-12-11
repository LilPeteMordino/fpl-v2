"""Small SVG charts drawn on the server (Step 6). No scripts.

st.html strips inline <svg>, so charts are <img> tags with the SVG as a data URI; colours
are literal because an image can't see the page's CSS."""
from __future__ import annotations

import base64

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
