import json
from decimal import Decimal

import pytest

from apps.ingestion.extraction import ExtractionError
from apps.ingestion.schemas import CoursePOContribution
from apps.ingestion.tests.fixtures import ALL_POS, assessment, cse311, link, lo
from apps.ingestion.validation import (
    NO_LEARNING_OUTCOMES,
    NOT_A_SYLLABUS,
    Origin,
    ReviewDraft,
    derive_draft,
)


def _number(draft):
    return {lo.key: lo.number for lo in draft.los}


def cells(draft):
    """{(assessment key, LO number): (weight, origin)}: LO numbers read better in assertions than keys."""
    n = _number(draft)
    return {(c.assessment_key, n[c.lo_key]): (c.weight, c.origin) for c in draft.a_lo}


def links(draft):
    n = _number(draft)
    return {(n[c.lo_key], c.po_number): (c.weight, c.origin) for c in draft.lo_po}


def test_clean_extraction_has_no_warnings():
    draft = derive_draft(cse311(), ALL_POS)
    assert draft.warnings == []
    assert [lo.number for lo in draft.los] == [1, 2, 3, 4]
    assert [a.key for a in draft.assessments] == ["a1", "a2", "a3", "a4"]
    assert draft.assessments[0].max_score == Decimal("100")


def test_not_a_syllabus_fails():
    with pytest.raises(ExtractionError, match="doesn't look like a course syllabus") as info:
        derive_draft(cse311(is_course_syllabus=False, learning_outcomes=[], assessments=[], lo_po_links=[]), ALL_POS)
    assert str(info.value) == NOT_A_SYLLABUS


def test_no_learning_outcomes_fails():
    with pytest.raises(ExtractionError) as info:
        derive_draft(cse311(learning_outcomes=[], lo_po_links=[]), ALL_POS)
    assert str(info.value) == NO_LEARNING_OUTCOMES


def test_gapped_lo_numbers_are_renumbered_and_references_follow():
    extraction = cse311(
        learning_outcomes=[lo(1, "One"), lo(2, "Two"), lo(4, "Four")],
        assessments=[assessment("Final", "final", 100.0, measures=[4], stated=True)],
        lo_po_links=[link(4, 3, 5, stated=True)],
    )
    draft = derive_draft(extraction, ALL_POS)
    assert [lo.number for lo in draft.los] == [1, 2, 3]
    assert cells(draft) == {("a1", 3): (Decimal("100.00"), Origin.DERIVED)}
    assert links(draft) == {(3, 3): (5, Origin.DOCUMENT)}
    assert any("renumbered" in w for w in draft.warnings)


def test_duplicate_lo_numbers_warn_twice():
    extraction = cse311(
        learning_outcomes=[lo(1, "A"), lo(1, "B"), lo(2, "C")],
        lo_po_links=[],
        assessments=[assessment("Final", "final", 100.0, measures=[1, 2])],
    )
    draft = derive_draft(extraction, ALL_POS)
    assert [lo.description for lo in draft.los] == ["A", "B", "C"]
    assert any("used twice" in w for w in draft.warnings)


def test_reference_to_missing_lo_is_dropped():
    extraction = cse311(assessments=[assessment("Final", "final", 100.0, measures=[1, 9])])
    draft = derive_draft(extraction, ALL_POS)
    assert ("a1", 1) in cells(draft)
    assert all(lo_number != 9 for _, lo_number in cells(draft))
    assert any("learning outcome 9, which doesn't exist" in w for w in draft.warnings)


def test_po_outside_active_set_is_dropped():
    draft = derive_draft(cse311(lo_po_links=[link(1, 12, 3), link(1, 2, 3)]), ALL_POS)
    assert links(draft) == {(1, 2): (3, Origin.AI_SUGGESTED)}
    assert any("PO 12" in w for w in draft.warnings)


@pytest.mark.parametrize(("given", "expected"), [(0, 1), (-2, 1), (6, 5), (9, 5)])
def test_lo_po_weight_from_the_document_is_clamped(given, expected):
    draft = derive_draft(cse311(lo_po_links=[link(1, 2, given, stated=True)]), ALL_POS)
    assert links(draft)[(1, 2)] == (expected, Origin.DOCUMENT)
    assert any("weights are 1–5" in w for w in draft.warnings)


@pytest.mark.parametrize("given", [0, -2, 6, 9])
def test_out_of_range_suggestion_is_dropped(given):
    # Spec §7.6 / T1.3 AC1: no document evidence, so there is nothing to keep at the nearest legal value.
    draft = derive_draft(cse311(lo_po_links=[link(1, 2, given), link(1, 3, 4)]), ALL_POS)
    assert links(draft) == {(1, 3): (4, Origin.AI_SUGGESTED)}
    assert any("LO 1 → PO 2" in w and "removed" in w for w in draft.warnings)


def test_suggestion_lowered_to_course_level():
    extraction = cse311(
        course_po_contributions=[CoursePOContribution(po_number=5, level=3), CoursePOContribution(po_number=6, level=0)],
        lo_po_links=[link(3, 5, 5), link(3, 6, 4), link(2, 5, 5, stated=True)],
    )
    draft = derive_draft(extraction, ALL_POS)
    assert links(draft)[(3, 5)] == (3, Origin.AI_SUGGESTED)  # lowered 5 → 3
    assert (3, 6) not in links(draft)  # level 0 → removed
    assert links(draft)[(2, 5)] == (5, Origin.DOCUMENT)  # stated links are never lowered
    assert draft.course_po_levels == {5: 3, 6: 0}


def test_course_weights_not_summing_to_100_warn_but_keep():
    extraction = cse311(assessments=[assessment("Midterm", "midterm", 30.0, [1]), assessment("Final", "final", 60.0, [2, 3, 4])])
    draft = derive_draft(extraction, ALL_POS)
    assert [a.course_weight for a in draft.assessments] == [Decimal("30.00"), Decimal("60.00")]
    assert "Course weights add up to 90%, not 100%." in draft.warnings


def test_course_weights_within_one_percent_do_not_warn():
    extraction = cse311(assessments=[assessment("Midterm", "midterm", 33.3, [1, 2]), assessment("Final", "final", 66.6, [3, 4])])
    draft = derive_draft(extraction, ALL_POS)
    assert not any("add up to" in w for w in draft.warnings)


def test_missing_max_score_defaults_to_100():
    extraction = cse311(
        assessments=[
            assessment("Quiz", "quiz", 100.0, [1, 2, 3, 4], max_score=None),
        ]
    )
    assert derive_draft(extraction, ALL_POS).assessments[0].max_score == Decimal("100")


def test_explicit_max_score_is_kept():
    extraction = cse311(assessments=[assessment("Quiz", "quiz", 100.0, [1, 2, 3, 4], max_score=20.0)])
    assert derive_draft(extraction, ALL_POS).assessments[0].max_score == Decimal("20.00")


def test_derived_weight_is_the_course_weight():
    draft = derive_draft(cse311(), ALL_POS)
    assert cells(draft) == {
        ("a1", 1): (Decimal("25.00"), Origin.AI_SUGGESTED),
        ("a1", 2): (Decimal("25.00"), Origin.AI_SUGGESTED),
        ("a2", 1): (Decimal("25.00"), Origin.AI_SUGGESTED),
        ("a2", 2): (Decimal("25.00"), Origin.AI_SUGGESTED),
        ("a3", 2): (Decimal("10.00"), Origin.AI_SUGGESTED),
        ("a4", 3): (Decimal("40.00"), Origin.AI_SUGGESTED),
        ("a4", 4): (Decimal("40.00"), Origin.AI_SUGGESTED),
    }


def test_stated_measures_are_marked_derived():
    extraction = cse311(assessments=[assessment("Final", "final", 100.0, [1, 2, 3, 4], stated=True)])
    assert {origin for _, origin in cells(derive_draft(extraction, ALL_POS)).values()} == {Origin.DERIVED}


def test_missing_course_weights_mean_equal_arrows():
    extraction = cse311(
        assessments=[assessment("Midterm", "midterm", 40.0, [1, 2]), assessment("Project", "project", None, [3, 4])]
    )
    draft = derive_draft(extraction, ALL_POS)
    assert {w for w, _ in cells(draft).values()} == {Decimal("100")}
    assert any("No course weight found for: Project" in w for w in draft.warnings)


def test_zero_weight_assessment_feeds_nothing():
    extraction = cse311(assessments=[assessment("Bonus", "other", 0.0, [1]), assessment("Final", "final", 100.0, [1, 2, 3, 4])])
    draft = derive_draft(extraction, ALL_POS)
    assert all(key != "a1" for key, _ in cells(draft))
    assert any("worth 0%" in w for w in draft.warnings)


def test_unassessed_lo_and_unused_assessment_are_flagged():
    extraction = cse311(assessments=[assessment("Midterm", "midterm", 50.0, [1, 2]), assessment("Quiz", "quiz", 50.0, [])])
    draft = derive_draft(extraction, ALL_POS)
    assert "LO 3 is not assessed by anything yet." in draft.warnings
    assert "Quiz doesn't measure any learning outcome yet, so its grades won't count." in draft.warnings


def test_duplicate_assessment_names_are_made_unique():
    extraction = cse311(assessments=[assessment("Quiz", "quiz", 50.0, [1, 2]), assessment("quiz", "quiz", 50.0, [3, 4])])
    draft = derive_draft(extraction, ALL_POS)
    assert [a.name for a in draft.assessments] == ["Quiz", "quiz (2)"]


def test_model_warnings_are_passed_through():
    draft = derive_draft(cse311(warnings=["The weights table is blurry."]), ALL_POS)
    assert draft.warnings[-1] == "From the document reader: The weights table is blurry."


def test_draft_survives_a_json_round_trip():
    draft = derive_draft(cse311(), ALL_POS)
    assert ReviewDraft.from_json(json.loads(json.dumps(draft.to_json()))) == draft
