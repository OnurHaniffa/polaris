from decimal import Decimal

from apps.ingestion.extraction import cost_usd


def test_gpt_5_mini_pricing():
    # Dated snapshot names (what the API reports back) match by prefix.
    assert cost_usd("gpt-5-mini-2025-08-07", 1_000_000, 1_000_000) == Decimal("2.2500")
    assert cost_usd("gpt-5-mini", 15_000, 8_000) == Decimal("0.0198")  # a typical syllabus


def test_gpt_5_4_mini_pricing():
    # The default since 21 Dec, when gpt-5-mini was retired. $0.75 in / $4.50 out per million.
    assert cost_usd("gpt-5.4-mini-2026-03-17", 1_000_000, 1_000_000) == Decimal("5.2500")
    assert cost_usd("gpt-5.4-mini", 2_191, 2_761) == Decimal("0.0141")  # the CSE 311 syllabus read, 21 Dec


def test_unknown_model_costs_zero_rather_than_crashing():
    assert cost_usd("some-future-model", 10, 10) == Decimal("0")
