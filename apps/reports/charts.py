"""Turn engine results into JSON for Chart.js. Numbers are rounded exactly like |score."""
from decimal import Decimal

from apps.scoring.engine import display


def chart_number(value: Decimal | None) -> float | None:
    """The number the table shows, as a float for the chart (None → a gap)."""
    return None if value is None else float(display(value))


def profile_payload(*, pos, rows, shares, offerings, trend, threshold) -> dict:
    labels = [f"PO {po.number}" for po in pos]
    contributing = sorted(
        {offering_id for per_po in shares.values() for offering_id in per_po},
        key=lambda oid: (offerings[oid].term.starts_on, offerings[oid].course.code),
    )
    return {
        "labels": labels,
        "names": [po.short_name for po in pos],
        "threshold": chart_number(threshold),
        "scores": [chart_number(row.score) for row in rows],
        "contributions": [
            {
                "label": f"{offerings[oid].course.code} ({offerings[oid].term.code})",
                "data": [chart_number(shares.get(po.id, {}).get(oid)) for po in pos],
            }
            for oid in contributing
        ],
        "trend": {
            "labels": [term.name for term in trend.terms],
            "datasets": [
                {"label": f"PO {po.number}", "data": [chart_number(v) for v in trend.series[po.id]]}
                for po in pos
            ],
        },
    }
