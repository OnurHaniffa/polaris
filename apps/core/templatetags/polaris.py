"""Template filters every page uses. Load with {% load polaris %}.

The |score filter is the ONLY way a score is printed (spec §8.2, policy P7): one decimal,
half-up, and an em dash for "no evidence". It reuses engine.display so the rounding rule
lives in exactly one place."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django import template
from django.utils.translation import get_language

from apps.scoring.engine import display

register = template.Library()


def _to_decimal(value):
    if value is None or value == "":
        return None
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _turkish() -> bool:
    return (get_language() or "").startswith("tr")  # None under translation.override(None)


@register.filter
def score(value):
    """86 → "86.0", Decimal("84.95") → "85.0", None → "—"."""
    formatted = display(_to_decimal(value))
    return formatted.replace(".", ",") if _turkish() else formatted


@register.filter
def pct(value):
    """A 0..1 share as a whole percentage: Decimal("0.2857") → "29%", None → "—"."""
    value = _to_decimal(value)
    if value is None:
        return "—"
    return f"{(value * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP)}%"


@register.filter
def weight(value):
    """A weight without trailing zeros: Decimal("40.00") → "40", Decimal("12.50") → "12.5"."""
    value = _to_decimal(value)
    if value is None:
        return ""
    text = format(value.normalize(), "f")
    return text.replace(".", ",") if _turkish() else text


@register.simple_tag(takes_context=True)
def query_transform(context, **changes):
    """Rebuild the current query string with some keys changed, for filter links:
    <a href="{% query_transform term='2026F' %}">. Returns a leading "?" and is never
    empty, so the link always stays on the page. A value of None or "" removes the key."""
    params = context["request"].GET.copy()
    for key, value in changes.items():
        if value is None or value == "":
            params.pop(key, None)
        else:
            params[key] = value
    return "?" + params.urlencode()


@register.filter
def get_item(mapping, key):
    """{{ some_dict|get_item:key }}. Returns None for a missing key."""
    return mapping.get(key) if mapping is not None else None


@register.filter
def po_short(po):
    if _turkish() and getattr(po, "short_name_tr", ""):
        return po.short_name_tr
    return po.short_name


@register.filter
def po_description(po):
    if _turkish() and getattr(po, "description_tr", ""):
        return po.description_tr
    return po.description
