#!/usr/bin/env python3
"""Generate the launcher's original night-sky background (no third-party assets).

Produces assets/background.png (1920x1080). Run with the project's venv:
    .venv/bin/python tools/make_background.py
"""
from __future__ import annotations

import math
import random
from pathlib import Path

from PySide6.QtCore import QByteArray
from PySide6.QtGui import QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

W, H = 1920, 1080
ASSETS = Path(__file__).resolve().parent.parent / "gclauncher" / "assets"
OUT = ASSETS / "background.png"
ICON_OUT = ASSETS / "icon.png"


def stars(n: int, seed: int, y_max: float, rmin: float, rmax: float) -> str:
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        x = rng.uniform(0, W)
        y = rng.uniform(0, y_max)
        r = rng.uniform(rmin, rmax)
        o = rng.uniform(0.25, 0.95)
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.2f}" fill="#eaf2ff" opacity="{o:.2f}"/>')
    return "\n".join(out)


def ridge(y_base: float, amp: float, step: int, seed: int, color: str, opacity: float) -> str:
    rng = random.Random(seed)
    pts = [(0, H)]
    x = 0
    y = y_base
    while x <= W:
        y = y_base + math.sin(x / 140.0 + seed) * amp * 0.4 + rng.uniform(-amp, amp) * 0.5
        pts.append((x, y))
        x += step
    pts.append((W, H))
    d = " ".join(f"{x:.0f},{y:.0f}" for x, y in pts)
    return f'<polygon points="{d}" fill="{color}" opacity="{opacity:.2f}"/>'


def svg() -> str:
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">
  <defs>
    <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0"   stop-color="#0a1030"/>
      <stop offset="0.45" stop-color="#121a3e"/>
      <stop offset="0.75" stop-color="#1b2a4a"/>
      <stop offset="1"   stop-color="#243b52"/>
    </linearGradient>
    <radialGradient id="moonGlow" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0"   stop-color="#eaf2ff" stop-opacity="0.9"/>
      <stop offset="0.25" stop-color="#cdd9ff" stop-opacity="0.35"/>
      <stop offset="1"   stop-color="#cdd9ff" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="moon" cx="0.42" cy="0.40" r="0.62">
      <stop offset="0" stop-color="#ffffff"/>
      <stop offset="1" stop-color="#d7e2ff"/>
    </radialGradient>
    <linearGradient id="mist" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#8ea8d8" stop-opacity="0"/>
      <stop offset="1" stop-color="#b9cdf0" stop-opacity="0.22"/>
    </linearGradient>
    <radialGradient id="warm" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0" stop-color="#f6c453" stop-opacity="0.18"/>
      <stop offset="1" stop-color="#f6c453" stop-opacity="0"/>
    </radialGradient>
  </defs>

  <rect width="{W}" height="{H}" fill="url(#sky)"/>

  <!-- stars -->
  {stars(260, 1, H * 0.72, 0.4, 1.3)}
  {stars(60, 7, H * 0.5, 1.0, 2.1)}

  <!-- moon -->
  <circle cx="{W*0.76:.0f}" cy="{H*0.26:.0f}" r="260" fill="url(#moonGlow)"/>
  <circle cx="{W*0.76:.0f}" cy="{H*0.26:.0f}" r="78" fill="url(#moon)"/>

  <!-- distant silhouettes -->
  {ridge(H*0.62, 70, 90, 3, "#0d1636", 0.55)}
  {ridge(H*0.70, 90, 70, 11, "#0a1130", 0.75)}
  {ridge(H*0.80, 70, 55, 23, "#070c22", 0.92)}

  <!-- warm horizon haze + mist -->
  <ellipse cx="{W*0.5:.0f}" cy="{H*0.92:.0f}" rx="{W*0.6:.0f}" ry="220" fill="url(#warm)"/>
  <rect x="0" y="{H*0.55:.0f}" width="{W}" height="{H*0.45:.0f}" fill="url(#mist)"/>

  <!-- subtle vignette -->
  <rect width="{W}" height="{H}" fill="#05060f" opacity="0.10"/>
</svg>"""


def icon_svg() -> str:
    # A round night-sky emblem: crescent moon + star over a hill. Original art.
    return """<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#1b2a4a"/>
      <stop offset="1" stop-color="#0a1030"/>
    </linearGradient>
    <linearGradient id="hill" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#5be0a0"/>
      <stop offset="1" stop-color="#2f9f78"/>
    </linearGradient>
  </defs>
  <rect x="8" y="8" width="240" height="240" rx="56" fill="url(#bg)"/>
  <circle cx="170" cy="92" r="40" fill="#f6e9b8"/>
  <circle cx="186" cy="80" r="36" fill="url(#bg)"/>
  <g fill="#eaf2ff">
    <circle cx="80" cy="70" r="3"/>
    <circle cx="110" cy="110" r="2.3"/>
    <circle cx="64" cy="120" r="2"/>
    <path d="M118 54 l3.2 8 8.4 0.6 -6.4 5.5 2 8.2 -7.2 -4.5 -7.2 4.5 2 -8.2 -6.4 -5.5 8.4 -0.6 z" opacity="0.95"/>
  </g>
  <path d="M8 196 q60 -46 120 -10 q60 36 120 -6 l0 64 q-8 8 -56 8 l-128 0 q-48 0 -56 -8 z" fill="url(#hill)"/>
</svg>"""


def render(svg_text: str, w: int, h: int, out: Path) -> None:
    renderer = QSvgRenderer(QByteArray(svg_text.encode()))
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    renderer.render(p)
    p.end()
    img.save(str(out), "PNG")
    print("wrote", out, out.stat().st_size, "bytes")


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    render(svg(), W, H, OUT)
    render(icon_svg(), 256, 256, ICON_OUT)


if __name__ == "__main__":
    main()
