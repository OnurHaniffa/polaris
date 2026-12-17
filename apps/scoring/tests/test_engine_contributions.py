from decimal import Decimal

from hypothesis import given, settings
from hypothesis import strategies as st

from apps.scoring.engine import (
    Edge,
    OfferingInputs,
    compute_student_profile,
    contribution_by_offering,
    display,
    evidence_offerings,
)

D = Decimal


def elif_inputs(offering_id=7):
    return OfferingInputs(
        offering_id=offering_id,
        grades={1: D(90), 2: D(80)},
        max_scores={1: D(100), 2: D(100)},
        assessment_lo_edges=(Edge(1, "lo1", D(60)), Edge(2, "lo1", D(40)), Edge(1, "lo2", D(40)), Edge(2, "lo2", D(100))),
        lo_po_edges=(Edge("lo1", "po1", D(4)), Edge("lo2", "po1", D(2)), Edge("lo2", "po2", D(5))),
    )


def single_lo(offering_id, grade, po_weight):
    return OfferingInputs(
        offering_id=offering_id,
        grades={1: D(grade)},
        max_scores={1: D(100)},
        assessment_lo_edges=(Edge(1, "lo", D(100)),),
        lo_po_edges=(Edge("lo", "po1", D(po_weight)),),
    )


def test_single_course_gets_the_whole_score():
    profile = compute_student_profile([elif_inputs()])
    shares = contribution_by_offering(profile)

    assert display(shares["po1"][7]) == "85.0"
    assert display(shares["po2"][7]) == "82.9"


def test_two_courses_split_the_score_by_weighted_points():
    # A: LO 80 at weight 3, B: LO 60 at weight 1 → PO = (240 + 60) / 4 = 75 = 60 + 15
    profile = compute_student_profile([single_lo(1, 80, 3), single_lo(2, 60, 1)])
    shares = contribution_by_offering(profile)

    assert shares["po1"] == {1: D(60), 2: D(15)}
    assert profile.po_scores["po1"].score == D(75)


def test_links_without_lo_score_are_ignored():
    ungraded = OfferingInputs(
        offering_id=2,
        grades={},
        max_scores={1: D(100)},
        assessment_lo_edges=(Edge(1, "lo", D(100)),),
        lo_po_edges=(Edge("lo", "po1", D(5)),),
    )
    profile = compute_student_profile([single_lo(1, 70, 2), ungraded])

    assert contribution_by_offering(profile)["po1"] == {1: D(70)}
    assert evidence_offerings(profile) == {"po1": {1}}


def test_po_without_evidence_is_absent():
    ungraded = OfferingInputs(
        offering_id=1,
        grades={},
        max_scores={1: D(100)},
        assessment_lo_edges=(Edge(1, "lo", D(100)),),
        lo_po_edges=(Edge("lo", "po1", D(5)),),
    )
    profile = compute_student_profile([ungraded])

    assert contribution_by_offering(profile) == {}
    assert evidence_offerings(profile) == {}


@st.composite
def student_inputs(draw):
    offerings = []
    for offering_id in range(1, draw(st.integers(1, 4)) + 1):
        lo_ids = range(1, draw(st.integers(1, 3)) + 1)
        graded = draw(st.booleans())
        offerings.append(
            OfferingInputs(
                offering_id=offering_id,
                grades={1: draw(st.decimals(min_value=0, max_value=100, places=1))} if graded else {},
                max_scores={1: D(100)},
                assessment_lo_edges=tuple(Edge(1, lo, D(draw(st.integers(1, 100)))) for lo in lo_ids),
                lo_po_edges=tuple(
                    Edge(lo, po, D(draw(st.integers(1, 5))))
                    for lo in lo_ids
                    for po in sorted(draw(st.sets(st.integers(1, 4), min_size=1, max_size=3)))
                ),
            )
        )
    return offerings


@settings(max_examples=300)
@given(student_inputs())
def test_shares_always_add_up_to_the_po_score(inputs):
    profile = compute_student_profile(inputs)
    shares = contribution_by_offering(profile)

    for po_id, node in profile.po_scores.items():
        if node.score is None:
            assert po_id not in shares
            continue
        total = sum(shares[po_id].values(), D(0))
        assert abs(total - node.score) < D("1e-20")
        assert all(v >= 0 for v in shares[po_id].values())
        assert set(shares[po_id]) == evidence_offerings(profile)[po_id]
