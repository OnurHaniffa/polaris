"""Check and complete what the model extracted, before any human sees it (spec §7.6).

`derive_draft` is pure: an extraction and the set of valid PO numbers in, a ReviewDraft out.
`validate_and_derive` is the thin wrapper the Celery task calls; it only looks up the PO numbers.
Nothing here writes to the database. The draft is stored as JSON on the IngestionJob and edited
on the review screen (S6-02) before Apply (S6-03) creates real rows."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from decimal import Decimal

from .extraction import ExtractionError
from .schemas import SyllabusExtraction

HUNDRED = Decimal("100")
TWO_PLACES = Decimal("0.01")
WEIGHT_SUM_TOLERANCE = Decimal("1")

NOT_A_SYLLABUS = "This doesn't look like a course syllabus. Upload the course's syllabus, or set the course up manually."
NO_LEARNING_OUTCOMES = (
    "We couldn't find learning outcomes in this document. Set the course up manually, or upload the page that lists them."
)


class Origin:
    """Where a value in the review draft came from. Drives the cell colours (spec §8.2).
    The strings match GridCell.origin in apps/outcomes/matrix.py (S2-05)."""

    DOCUMENT = "document"  # read from a table or statement in the syllabus (blue)
    DERIVED = "derived"  # link stated in the document, weight computed by the §7.6 rule (teal)
    AI_SUGGESTED = "ai_suggested"  # proposed by the model, not in the document (violet)
    MANUAL = "manual"  # typed or changed by a human on the review screen (no colour)


@dataclass
class DraftCourse:
    code: str | None = None
    title: str | None = None
    credits: Decimal | None = None
    ects: Decimal | None = None
    language: str | None = None


@dataclass
class DraftLO:
    key: str  # stable id inside the draft, e.g. "l1". Never shown to the user
    number: int  # 1..n, contiguous
    description: str
    source_quote: str = ""


@dataclass
class DraftAssessment:
    key: str  # stable id inside the draft, e.g. "a1" (names can be edited)
    name: str
    kind: str  # one of Assessment.Kind values
    max_score: Decimal
    course_weight: Decimal | None
    source_quote: str = ""


@dataclass
class DraftALO:
    assessment_key: str
    lo_key: str
    weight: Decimal  # 0 < w <= 100
    origin: str  # DERIVED or AI_SUGGESTED from the extraction; MANUAL after a human edit


@dataclass
class DraftLOPO:
    lo_key: str
    po_number: int  # number inside the offering program's active PO set
    weight: int  # 1..5
    origin: str  # DOCUMENT or AI_SUGGESTED from the extraction; MANUAL after a human edit
    rationale: str = ""


def _dec(v):
    return None if v is None else Decimal(str(v))


@dataclass
class ReviewDraft:
    course: DraftCourse
    los: list[DraftLO]
    assessments: list[DraftAssessment]
    a_lo: list[DraftALO]
    lo_po: list[DraftLOPO]
    course_po_levels: dict[int, int] = field(default_factory=dict)  # PO number -> 0..5
    warnings: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        """JSON-safe dict for IngestionJob.result: Decimal -> str, dict keys -> str."""

        def conv(v):
            if isinstance(v, Decimal):
                return str(v)
            if isinstance(v, dict):
                return {str(k): conv(x) for k, x in v.items()}
            if isinstance(v, list):
                return [conv(x) for x in v]
            return v

        return conv(asdict(self))

    @classmethod
    def from_json(cls, data: dict) -> ReviewDraft:
        c = data.get("course") or {}
        return cls(
            course=DraftCourse(
                code=c.get("code"),
                title=c.get("title"),
                credits=_dec(c.get("credits")),
                ects=_dec(c.get("ects")),
                language=c.get("language"),
            ),
            los=[DraftLO(**lo) for lo in data["los"]],
            assessments=[
                DraftAssessment(
                    key=a["key"],
                    name=a["name"],
                    kind=a["kind"],
                    max_score=Decimal(a["max_score"]),
                    course_weight=_dec(a["course_weight"]),
                    source_quote=a.get("source_quote", ""),
                )
                for a in data["assessments"]
            ],
            a_lo=[DraftALO(x["assessment_key"], x["lo_key"], Decimal(x["weight"]), x["origin"]) for x in data["a_lo"]],
            lo_po=[
                DraftLOPO(x["lo_key"], int(x["po_number"]), int(x["weight"]), x["origin"], x.get("rationale", ""))
                for x in data["lo_po"]
            ],
            course_po_levels={int(k): int(v) for k, v in (data.get("course_po_levels") or {}).items()},
            warnings=list(data.get("warnings") or []),
        )


def to_decimal(value: float | None) -> Decimal | None:
    """Floats from JSON -> Decimal via str, so 25.0 stays 25.0 and never 25.000000000000001."""
    return None if value is None else Decimal(str(value)).quantize(TWO_PLACES)


def derive_draft(extraction: SyllabusExtraction, valid_po_numbers: set[int]) -> ReviewDraft:
    """Apply every row of the §7.6 table. Raises ExtractionError for the two fatal cases."""
    if not extraction.is_course_syllabus:
        raise ExtractionError(NOT_A_SYLLABUS)
    if not extraction.learning_outcomes:
        raise ExtractionError(NO_LEARNING_OUTCOMES)

    warnings: list[str] = []

    # 1. Learning outcomes: renumber 1..n in document order if the numbers are odd.
    original_numbers = [lo.number for lo in extraction.learning_outcomes]
    expected = list(range(1, len(original_numbers) + 1))
    renumber: dict[int, int] = {}
    for new_number, old_number in enumerate(original_numbers, start=1):
        renumber.setdefault(old_number, new_number)  # a duplicated number keeps its first position
    if original_numbers != expected:
        warnings.append(
            f"Learning outcome numbers in the document were {', '.join(map(str, original_numbers))}; "
            f"we renumbered them 1–{len(expected)} in the order they appear."
        )
        if len(set(original_numbers)) != len(original_numbers):
            warnings.append(
                "Some learning outcome numbers were used twice. References to a repeated "
                "number were linked to its first occurrence: check the mapping grids."
            )
    los = [
        DraftLO(f"l{n}", n, lo.description.strip(), lo.source_quote.strip())
        for n, lo in enumerate(extraction.learning_outcomes, start=1)
    ]
    key_of = {lo.number: lo.key for lo in los}  # new LO number -> draft key

    # 2. Assessments: defaults, ranges, unique names.
    assessments: list[DraftAssessment] = []
    used_names: set[str] = set()
    for index, a in enumerate(extraction.assessments, start=1):
        name = a.name.strip() or f"Assessment {index}"
        if name.casefold() in used_names:
            new_name = f"{name} ({index})"
            warnings.append(f"Two assessments were called “{name}”; the second is now “{new_name}”.")
            name = new_name
        used_names.add(name.casefold())

        max_score = to_decimal(a.max_score)
        if max_score is None or max_score <= 0:
            if max_score is not None:
                warnings.append(f"{name}: the maximum score {a.max_score} is not positive; we used 100.")
            max_score = HUNDRED

        weight = to_decimal(a.course_weight_percent)
        if weight is not None and not (0 <= weight <= HUNDRED):
            warnings.append(f"{name}: a course weight of {a.course_weight_percent}% is impossible; we cleared it.")
            weight = None
        assessments.append(
            DraftAssessment(
                key=f"a{index}",
                name=name,
                kind=a.kind,
                max_score=max_score,
                course_weight=weight,
                source_quote=a.source_quote.strip(),
            )
        )

    weights = [a.course_weight for a in assessments]
    if assessments and all(w is not None for w in weights):
        total = sum(weights, Decimal("0"))
        if abs(total - HUNDRED) > WEIGHT_SUM_TOLERANCE:
            warnings.append(f"Course weights add up to {total.normalize():f}%, not 100%.")
    elif any(w is None for w in weights):
        missing = [a.name for a in assessments if a.course_weight is None]
        warnings.append(
            f"No course weight found for: {', '.join(missing)}. "
            "Every assessment counts equally towards its learning outcomes until you set one."
        )

    # 3. Assessment → LO arrows, with the derived weight rule.
    all_weights_known = bool(assessments) and all(w is not None for w in weights)
    a_lo: list[DraftALO] = []
    for source, draft in zip(extraction.assessments, assessments, strict=True):
        if all_weights_known and draft.course_weight == 0:
            if source.measures_lo_numbers:
                warnings.append(f"{draft.name} is worth 0% of the grade, so it feeds no learning outcome.")
            continue
        arrow_weight = draft.course_weight if all_weights_known else HUNDRED
        origin = Origin.DERIVED if source.measures_stated_in_document else Origin.AI_SUGGESTED
        seen: set[int] = set()
        for old_number in source.measures_lo_numbers:
            lo_number = renumber.get(old_number)
            if lo_number is None:
                warnings.append(
                    f"{draft.name} refers to learning outcome {old_number}, which doesn't exist. We removed that link."
                )
                continue
            if lo_number in seen:
                continue
            seen.add(lo_number)
            a_lo.append(DraftALO(draft.key, key_of[lo_number], arrow_weight, origin))

    # 4. Course-level PO contribution table (Bologna syllabi).
    course_po_levels: dict[int, int] = {}
    for row in extraction.course_po_contributions:
        if row.po_number not in valid_po_numbers:
            warnings.append(
                f"The course contribution table mentions PO {row.po_number}, which is not one of the program's outcomes. Ignored."
            )
            continue
        course_po_levels[row.po_number] = min(max(row.level, 0), 5)

    # 5. LO → PO links.
    lo_po: list[DraftLOPO] = []
    seen_pairs: set[tuple[int, int]] = set()
    for link in extraction.lo_po_links:
        lo_number = renumber.get(link.lo_number)
        if lo_number is None:
            warnings.append(f"A program outcome link refers to learning outcome {link.lo_number}, which doesn't exist. Removed.")
            continue
        if link.po_number not in valid_po_numbers:
            warnings.append(
                f"LO {lo_number} was linked to PO {link.po_number}, which is not one of the program's outcomes. Removed."
            )
            continue
        if (lo_number, link.po_number) in seen_pairs:
            warnings.append(f"LO {lo_number} → PO {link.po_number} appeared twice; we kept the first.")
            continue
        weight = link.weight
        origin = Origin.DOCUMENT if link.stated_in_document else Origin.AI_SUGGESTED
        if not 1 <= weight <= 5:
            if origin == Origin.AI_SUGGESTED:
                # No document evidence: nothing to keep at the nearest legal value (spec §7.6, T1.3 AC1).
                warnings.append(
                    f"Suggested link LO {lo_number} → PO {link.po_number} removed: its weight {weight} is outside 1–5."
                )
                continue
            clamped = min(max(weight, 1), 5)
            warnings.append(f"LO {lo_number} → PO {link.po_number} had weight {weight}; weights are 1–5, so we used {clamped}.")
            weight = clamped
        level = course_po_levels.get(link.po_number)
        if origin == Origin.AI_SUGGESTED and level is not None and weight > level:
            if level == 0:
                warnings.append(
                    f"Suggested link LO {lo_number} → PO {link.po_number} removed: the syllabus "
                    f"says the course does not contribute to PO {link.po_number}."
                )
                continue
            warnings.append(
                f"Suggested link LO {lo_number} → PO {link.po_number} lowered from {weight} to "
                f"{level}, the course's stated contribution level."
            )
            weight = level
        seen_pairs.add((lo_number, link.po_number))
        lo_po.append(DraftLOPO(key_of[lo_number], link.po_number, weight, origin, link.rationale.strip()))

    # 6. Coverage hints, the same ideas as mapping lint L001 and L003.
    fed = {cell.lo_key for cell in a_lo}
    for lo in los:
        if lo.key not in fed:
            warnings.append(f"LO {lo.number} is not assessed by anything yet.")
    feeding = {cell.assessment_key for cell in a_lo}
    for a in assessments:
        if a.key not in feeding and not (all_weights_known and a.course_weight == 0):
            warnings.append(f"{a.name} doesn't measure any learning outcome yet, so its grades won't count.")

    warnings.extend(f"From the document reader: {w}" for w in extraction.warnings)

    return ReviewDraft(
        course=DraftCourse(
            code=extraction.course_code,
            title=extraction.course_title,
            credits=to_decimal(extraction.credits),
            ects=to_decimal(extraction.ects),
            language=extraction.language,
        ),
        los=los,
        assessments=assessments,
        a_lo=a_lo,
        lo_po=lo_po,
        course_po_levels=course_po_levels,
        warnings=warnings,
    )


def validate_and_derive(extraction: SyllabusExtraction, offering) -> ReviewDraft:
    """The task's entry point: looks up the active PO numbers of the offering's program."""
    from apps.catalog.selectors import active_po_set

    po_set = active_po_set(offering.course.program)
    valid = set(po_set.outcomes.values_list("number", flat=True))
    return derive_draft(extraction, valid)
