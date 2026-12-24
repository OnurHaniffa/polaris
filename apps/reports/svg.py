"""Server-side SVG charts for PDFs (WeasyPrint runs no JavaScript)."""

from __future__ import annotations

import math
from decimal import Decimal
from html import escape

SIZE = 320
CENTER = SIZE / 2
RADIUS = 120
BLUE = "#1f3a93"


def _point(i: int, n: int, fraction: float) -> tuple[float, float]:
    angle = -math.pi / 2 + 2 * math.pi * i / n  # first spoke points up
    return CENTER + RADIUS * fraction * math.cos(angle), CENTER + RADIUS * fraction * math.sin(angle)


def _polygon(points) -> str:
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in points)


def radar_svg(labels: list[str], values: list[Decimal | None], threshold: Decimal) -> str:
    """float is used only for pixel positions; the scores are already final."""
    if len(labels) != len(values) or len(labels) < 3:
        raise ValueError("A radar chart needs at least 3 spokes and one value per label.")
    n = len(labels)
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SIZE} {SIZE}" '
        f'width="{SIZE}" height="{SIZE}" role="img" aria-label="PO radar chart">'
    ]
    for ring in (0.25, 0.5, 0.75, 1.0):
        points = _polygon(_point(i, n, ring) for i in range(n))
        parts.append(f'<polygon points="{points}" fill="none" stroke="#ccc" stroke-width="0.5"/>')
    for i, label in enumerate(labels):
        x, y = _point(i, n, 1.0)
        lx, ly = _point(i, n, 1.13)
        parts.append(f'<line x1="{CENTER}" y1="{CENTER}" x2="{x:.1f}" y2="{y:.1f}" stroke="#ccc" stroke-width="0.5"/>')
        parts.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" font-size="9" text-anchor="middle" '
            f'dominant-baseline="middle">{escape(label)}</text>'
        )
    ring = float(threshold) / 100
    parts.append(
        f'<polygon points="{_polygon(_point(i, n, ring) for i in range(n))}" fill="none" '
        'stroke="#b02a37" stroke-width="1" stroke-dasharray="4 3"/>'
    )
    data = [_point(i, n, 0 if v is None else min(float(v), 100) / 100) for i, v in enumerate(values)]
    parts.append(f'<polygon points="{_polygon(data)}" fill="{BLUE}" fill-opacity="0.25" stroke="{BLUE}" stroke-width="1.5"/>')
    for (x, y), value in zip(data, values, strict=True):
        fill = "none" if value is None else BLUE  # hollow = no evidence, not a zero
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.5" fill="{fill}" stroke="{BLUE}"/>')
    parts.append("</svg>")
    return "".join(parts)
