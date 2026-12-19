from decimal import Decimal
from types import SimpleNamespace

from apps.reports.summary import plain_language_summary
from apps.scoring.engine import Edge, OfferingInputs, compute_student_profile

D = Decimal
POS = [
    SimpleNamespace(id=f"po{n}", number=n, short_name=name)
    for n, name in [(1, "Maths"), (2, "Problem solving"), (3, "Communication")]
]


def offering(offering_id, grade, links):
    return OfferingInputs(
        offering_id=offering_id,
        grades={1: D(grade)},
        max_scores={1: D(100)},
        assessment_lo_edges=(Edge(1, "lo", D(100)),),
        lo_po_edges=tuple(Edge("lo", po, D(w)) for po, w in links),
    )


def test_no_published_grades():
    profile = compute_student_profile([])
    assert plain_language_summary(profile, POS)[0].startswith("No published grades count")


def test_strongest_and_missing_evidence():
    profile = compute_student_profile([offering(1, "88.44", [("po2", 5)]), offering(2, 70, [("po1", 3)])])
    lines = plain_language_summary(profile, POS, threshold=D(60))

    assert lines[0] == "Your strongest outcome is PO 2 (Problem solving, 88.4)."
    assert lines[1] == "PO 3 has no evidence yet: none of your graded courses link to it so far."
    assert lines[2] == "Every outcome with evidence is at or above the program's threshold of 60.0."


def test_least_evidence_and_below_threshold():
    profile = compute_student_profile(
        [
            offering(1, 90, [("po1", 3), ("po2", 3), ("po3", 2)]),
            offering(2, 40, [("po1", 3), ("po2", 3)]),
        ]
    )
    lines = plain_language_summary(profile, POS, threshold=D(70))

    assert lines[1] == "PO 3 (Communication) has the least evidence so far: 1 course."
    assert lines[2] == "PO 1 and PO 2 are below the program's threshold of 70.0."


def test_tie_on_score_picks_lowest_po_number():
    profile = compute_student_profile([offering(1, 75, [("po1", 2), ("po3", 2)])])
    assert "PO 1 (Maths, 75.0)" in plain_language_summary(profile, POS)[0]
