"""Recorded-style extractions for tests. Shaped like what Claude returned for the real
CSE 311 Fall 2026 syllabus during the S5-03 spike, so tests exercise realistic data."""

from apps.ingestion.schemas import (
    ExtractedAssessment,
    ExtractedLO,
    ExtractedLOPOLink,
    SyllabusExtraction,
)

ALL_POS = set(range(1, 12))


def lo(number, description, quote=None):
    return ExtractedLO(number=number, description=description, source_quote=quote or description)


def assessment(name, kind, weight, measures=(), stated=False, max_score=None):
    return ExtractedAssessment(
        name=name,
        kind=kind,
        course_weight_percent=weight,
        max_score=max_score,
        measures_lo_numbers=list(measures),
        measures_stated_in_document=stated,
        source_quote=f"{name} {weight}%",
    )


def link(lo_number, po_number, weight, stated=False, rationale="Plausible link."):
    return ExtractedLOPOLink(
        lo_number=lo_number, po_number=po_number, weight=weight, stated_in_document=stated, rationale=rationale
    )


def cse311(**overrides) -> SyllabusExtraction:
    """The CSE 311 syllabus: 4 LOs, 4 assessments summing to 100, no PO table, suggested links."""
    data = dict(
        is_course_syllabus=True,
        course_code="CSE 311",
        course_title="Software",
        credits=3.0,
        ects=6.0,
        language="English",
        learning_outcomes=[
            lo(1, "Learn design choices & philosophy behind widely popular SD practices."),
            lo(2, "Learn agile-SD methodology & best practices & the soft skill-set."),
            lo(3, "Apply the skill-set on a team project."),
            lo(4, "Write a term report detailing your experience and exposure."),
        ],
        assessments=[
            assessment("Midterm I", "midterm", 25.0, measures=[1, 2]),
            assessment("Midterm II", "midterm", 25.0, measures=[1, 2]),
            assessment("Attendance & Participation & Preparation", "participation", 10.0, measures=[2]),
            assessment("Project (Presentations, Demo) – Final", "project", 40.0, measures=[3, 4]),
        ],
        course_po_contributions=[],
        lo_po_links=[
            link(1, 1, 3),
            link(2, 5, 4),
            link(3, 5, 5),
            link(3, 6, 4),
            link(4, 7, 4),
        ],
        warnings=[],
    )
    data.update(overrides)
    return SyllabusExtraction(**data)
