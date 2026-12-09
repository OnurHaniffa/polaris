from decimal import Decimal

from apps.ingestion.extraction import cost_usd


def test_opus_pricing():
    assert cost_usd("claude-opus-5-5", 1_000_000, 0) == Decimal("4.0000")
    assert cost_usd("claude-opus-5-5", 15_000, 8_000) == Decimal("0.2200")  # a typical syllabus


def test_sonnet_pricing_for_the_cheaper_fallback_plan():
    assert cost_usd("claude-sonnet-5-5", 15_000, 8_000) == Decimal("0.1100")


def test_unknown_model_costs_zero_rather_than_crashing():
    assert cost_usd("some-future-model", 10, 10) == Decimal("0")
