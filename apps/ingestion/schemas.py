"""What the model must return for a syllabus (spec §7.4). These Pydantic models are both the instruction
to the model (strict structured outputs turn them into a JSON schema) and the validator of what comes back."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

AssessmentKind = Literal["midterm", "final", "project", "quiz", "homework", "lab", "presentation", "participation", "other"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # → additionalProperties: false


class ExtractedLO(Strict):
    number: int
    description: str
    source_quote: str  # verbatim text from the document supporting this LO


class ExtractedAssessment(Strict):
    name: str  # "Midterm I"
    kind: AssessmentKind
    course_weight_percent: float | None  # share of the course grade, e.g. 25.0
    max_score: float | None  # usually None (→ 100)
    measures_lo_numbers: list[int]  # LOs this assessment measures, if the document says so
    measures_stated_in_document: bool
    source_quote: str


class ExtractedLOPOLink(Strict):
    lo_number: int
    po_number: int  # 1..11
    weight: int  # 1..5
    stated_in_document: bool  # True: read from a table. False: suggested by the model
    rationale: str  # one sentence; required when suggested


class CoursePOContribution(Strict):
    po_number: int
    level: int  # 0..5 as printed in a Bologna "contribution to program outcomes" table


class SyllabusExtraction(Strict):
    is_course_syllabus: bool  # False → we fail the job with a friendly message
    course_code: str | None
    course_title: str | None
    credits: float | None
    ects: float | None
    language: str | None
    learning_outcomes: list[ExtractedLO]
    assessments: list[ExtractedAssessment]
    course_po_contributions: list[CoursePOContribution]
    lo_po_links: list[ExtractedLOPOLink]
    warnings: list[str]  # ambiguities the model noticed, in plain English
