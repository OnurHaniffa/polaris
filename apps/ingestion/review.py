"""The review screen's form logic (T1.2 step 3). Pure: no database writes."""

from __future__ import annotations

import itertools
from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError

from apps.outcomes.matrix import (
    GridCell,
    GridCol,
    GridRow,
    WeightGrid,
    validate_assessment_lo_cell,
    validate_lo_po_cell,
)
from apps.outcomes.models import Assessment

from .validation import (
    DraftALO,
    DraftAssessment,
    DraftLO,
    DraftLOPO,
    Origin,
    ReviewDraft,
)

A_LO = "alo"
LO_PO = "lopo"


def cell_name(prefix: str, row_key: str, col_key: str | int) -> str:
    return f"{prefix}__{row_key}__{col_key}"


def new_key(taken: set[str]) -> str:
    for n in itertools.count(1):
        key = f"n{n}"
        if key not in taken:
            taken.add(key)
            return key
    raise AssertionError("unreachable")


def _fmt(value: Decimal | int | None) -> str:
    """40.00 -> '40', 33.50 -> '33.5'. Same idea as the |weight filter."""
    if value is None:
        return ""
    if isinstance(value, int):
        return str(value)
    text = format(value.normalize(), "f")
    return text


def decimal_input(attrs=None):
    """A text box for decimals. Not type=number: browsers show "25,00" in a Turkish locale."""
    return forms.TextInput(attrs={"class": "form-control form-control-sm pl-num", "inputmode": "decimal", **(attrs or {})})


class LOForm(forms.Form):
    key = forms.CharField(widget=forms.HiddenInput, required=False)
    source_quote = forms.CharField(widget=forms.HiddenInput, required=False)
    description = forms.CharField(
        label="Learning outcome", max_length=2000, widget=forms.Textarea(attrs={"rows": 2, "class": "form-control"})
    )


class AssessmentForm(forms.Form):
    key = forms.CharField(widget=forms.HiddenInput, required=False)
    source_quote = forms.CharField(widget=forms.HiddenInput, required=False)
    name = forms.CharField(max_length=100, widget=forms.TextInput(attrs={"class": "form-control form-control-sm"}))
    kind = forms.ChoiceField(choices=Assessment.Kind.choices, widget=forms.Select(attrs={"class": "form-select form-select-sm"}))
    # Optional with no initial value: a blank "add a row" line must stay untouched to be ignored.
    # An empty max score means 100.
    max_score = forms.DecimalField(
        max_digits=7,
        decimal_places=2,
        min_value=Decimal("0.01"),
        required=False,
        widget=decimal_input({"placeholder": "100"}),
    )
    course_weight = forms.DecimalField(
        label="Course %",
        max_digits=5,
        decimal_places=2,
        required=False,
        min_value=Decimal("0.01"),
        max_value=Decimal("100"),
        widget=decimal_input(),
    )


LOFormSet = forms.formset_factory(LOForm, extra=1, can_delete=True)
AssessmentFormSet = forms.formset_factory(AssessmentForm, extra=1, can_delete=True)


class ReviewForm:
    """Formsets for LOs and assessments plus both grids, built from a ReviewDraft."""

    def __init__(self, draft: ReviewDraft, po_set, data=None):
        self.draft = draft
        self.pos = list(po_set.outcomes.order_by("number"))
        self.data = data
        self.is_bound = data is not None
        self.lo_formset = LOFormSet(
            data,
            prefix="lo",
            initial=[{"key": lo.key, "description": lo.description, "source_quote": lo.source_quote} for lo in draft.los],
        )
        self.assessment_formset = AssessmentFormSet(
            data,
            prefix="as",
            initial=[
                {
                    "key": a.key,
                    "name": a.name,
                    "kind": a.kind,
                    "max_score": _fmt(a.max_score),
                    "course_weight": _fmt(a.course_weight),
                    "source_quote": a.source_quote,
                }
                for a in draft.assessments
            ],
        )
        self.cell_errors: dict[str, str] = {}
        self.non_form_errors: list[str] = []
        self._cleaned: ReviewDraft | None = None

    # ---------- validation ----------

    def is_valid(self) -> bool:
        if not self.is_bound:
            return False
        ok = self.lo_formset.is_valid() & self.assessment_formset.is_valid()
        if not ok:
            return False
        draft = self._build_draft()
        if not draft.los:
            self.non_form_errors.append("Keep at least one learning outcome.")
        names = [a.name.strip().casefold() for a in draft.assessments]
        if len(names) != len(set(names)):
            self.non_form_errors.append("Two assessments have the same name. Rename one of them.")
        if self.cell_errors or self.non_form_errors:
            return False
        self._cleaned = draft
        return True

    def to_draft(self) -> ReviewDraft:
        if self._cleaned is None:
            raise ValueError("call is_valid() first")
        return self._cleaned

    @staticmethod
    def _kept_forms(formset):
        """Rows that survive: not ticked for removal, and not the untouched blank extra row
        (an unchanged extra form validates with empty cleaned_data)."""
        return [f for f in formset.forms if f.cleaned_data and not f.cleaned_data.get("DELETE")]

    def _build_draft(self) -> ReviewDraft:
        old = self.draft
        taken = {lo.key for lo in old.los} | {a.key for a in old.assessments}

        los = []
        for number, f in enumerate(self._kept_forms(self.lo_formset), start=1):
            key = f.cleaned_data["key"] or new_key(taken)
            los.append(
                DraftLO(
                    key=key,
                    number=number,
                    description=f.cleaned_data["description"].strip(),
                    source_quote=f.cleaned_data["source_quote"] or "",
                )
            )
        assessments = []
        for f in self._kept_forms(self.assessment_formset):
            cd = f.cleaned_data
            assessments.append(
                DraftAssessment(
                    key=cd["key"] or new_key(taken),
                    name=cd["name"].strip(),
                    kind=cd["kind"],
                    max_score=cd["max_score"] or Decimal("100"),
                    course_weight=cd["course_weight"],
                    source_quote=cd["source_quote"] or "",
                )
            )

        old_alo = {(c.assessment_key, c.lo_key): c for c in old.a_lo}
        old_lopo = {(c.lo_key, c.po_number): c for c in old.lo_po}

        a_lo = []
        for a in assessments:
            for lo in los:
                name = cell_name(A_LO, a.key, lo.key)
                if name not in self.data:  # new row/column: not on the page yet
                    prev = old_alo.get((a.key, lo.key))
                    if prev:
                        a_lo.append(prev)
                    continue
                try:
                    value = validate_assessment_lo_cell(self.data.get(name, ""))
                except ValidationError as e:
                    self.cell_errors[name] = " ".join(e.messages)
                    continue
                if value is None:
                    continue
                prev = old_alo.get((a.key, lo.key))
                origin = prev.origin if prev and prev.weight == value else Origin.MANUAL
                a_lo.append(DraftALO(a.key, lo.key, value, origin))

        po_numbers = [po.number for po in self.pos]
        lo_po = []
        for lo in los:
            for number in po_numbers:
                name = cell_name(LO_PO, lo.key, number)
                if name not in self.data:
                    prev = old_lopo.get((lo.key, number))
                    if prev:
                        lo_po.append(prev)
                    continue
                try:
                    value = validate_lo_po_cell(self.data.get(name, ""))
                except ValidationError as e:
                    self.cell_errors[name] = " ".join(e.messages)
                    continue
                if value is None:
                    continue
                prev = old_lopo.get((lo.key, number))
                if prev and prev.weight == value:
                    lo_po.append(prev)
                else:
                    lo_po.append(DraftLOPO(lo.key, number, value, Origin.MANUAL))

        # Cells pointing at deleted rows or columns are dropped by construction:
        # the loops above only visit keys that are still present.

        draft = ReviewDraft(
            course=old.course,
            los=los,
            assessments=assessments,
            a_lo=a_lo,
            lo_po=lo_po,
            course_po_levels=dict(old.course_po_levels),
        )
        draft.warnings = review_warnings(draft)
        return draft

    # ---------- rendering ----------

    def grids(self) -> tuple[WeightGrid, WeightGrid]:
        return build_review_grids(self.draft, self.pos, posted=self.data, errors=self.cell_errors)


def build_review_grids(draft: ReviewDraft, pos, *, posted=None, errors=None):
    """Both grids for the template. `posted` (a QueryDict) wins over draft values so an
    invalid submission re-renders exactly what the user typed."""
    errors = errors or {}
    alo = {(c.assessment_key, c.lo_key): c for c in draft.a_lo}
    lopo = {(c.lo_key, c.po_number): c for c in draft.lo_po}

    def shown(name, current):
        if posted is not None and name in posted:
            return posted.get(name, "")
        return current

    a_lo_rows = []
    for a in draft.assessments:
        cells = []
        for lo in draft.los:
            name = cell_name(A_LO, a.key, lo.key)
            c = alo.get((a.key, lo.key))
            cells.append(
                GridCell(
                    name=name,
                    value=shown(name, _fmt(c.weight) if c else ""),
                    label=f"{a.name} to LO {lo.number}",
                    error=errors.get(name, ""),
                    origin=c.origin if c else "",
                )
            )
        a_lo_rows.append(GridRow(label=a.name, cells=cells, tooltip=a.source_quote))
    a_lo_grid = WeightGrid(
        kind="a_lo",
        caption="Assessment → LO weights (%). Blank = this assessment doesn't measure that LO.",
        cols=[GridCol(f"LO {lo.number}", lo.description) for lo in draft.los],
        rows=a_lo_rows,
    )

    lo_po_rows = []
    totals = {po.number: 0 for po in pos}
    for lo in draft.los:
        cells = []
        for po in pos:
            name = cell_name(LO_PO, lo.key, po.number)
            c = lopo.get((lo.key, po.number))
            if c:
                totals[po.number] += c.weight
            cells.append(
                GridCell(
                    name=name,
                    value=shown(name, str(c.weight) if c else ""),
                    label=f"LO {lo.number} to PO {po.number}",
                    error=errors.get(name, ""),
                    origin=c.origin if c else "",
                    rationale=c.rationale if c else "",
                )
            )
        lo_po_rows.append(GridRow(label=f"LO {lo.number}", cells=cells, tooltip=lo.description))
    levels = draft.course_po_levels
    cols = [
        GridCol(f"PO {po.number}", po.description + (f" (syllabus level: {levels[po.number]})" if po.number in levels else ""))
        for po in pos
    ]
    lo_po_grid = WeightGrid(
        kind="lo_po",
        caption="LO → PO weights (1–5). Blank = no contribution.",
        cols=cols,
        rows=lo_po_rows,
        footer=[str(totals[po.number]) for po in pos],
    )
    return a_lo_grid, lo_po_grid


def review_warnings(draft: ReviewDraft) -> list[str]:
    """Recomputed after every save, so the panel always describes what is on screen."""
    out = []
    weights = [a.course_weight for a in draft.assessments if a.course_weight is not None]
    if weights and abs(sum(weights) - Decimal("100")) > 1:
        out.append(f"Course weights sum to {_fmt(sum(weights))}%, not 100%.")
    if draft.assessments and len(weights) < len(draft.assessments):
        out.append("Some assessments have no course weight.")
    measured = {c.lo_key for c in draft.a_lo}
    linked = {c.lo_key for c in draft.lo_po}
    used = {c.assessment_key for c in draft.a_lo}
    for lo in draft.los:
        if lo.key not in measured:
            out.append(f"LO {lo.number} is not measured by any assessment, so it can never get a score.")
        if lo.key not in linked:
            out.append(f"LO {lo.number} has no PO link, so it contributes to no program outcome.")
    for a in draft.assessments:
        if a.key not in used:
            out.append(f"{a.name} measures no LO, so its grades won't count toward any score.")
    for c in draft.lo_po:
        level = draft.course_po_levels.get(c.po_number)
        if level is not None and c.weight > level:
            lo_number = next(lo.number for lo in draft.los if lo.key == c.lo_key)
            out.append(
                f"LO {lo_number} → PO {c.po_number} is {c.weight}, above the syllabus's course-level contribution ({level})."
            )
    return out


def course_mismatches(draft: ReviewDraft, offering) -> list[str]:
    """Fields where the syllabus disagrees with the catalog. Shown, never auto-fixed:
    the catalog belongs to the head (B3)."""

    def norm(s):
        return "".join((s or "").split()).casefold()

    course = offering.course
    out = []
    c = draft.course
    if c.code and norm(c.code) != norm(course.code):
        out.append(f"Code: syllabus says {c.code}, catalog says {course.code}")
    if c.title and norm(c.title) != norm(course.title):
        out.append(f"Title: syllabus says “{c.title}”, catalog says “{course.title}”")
    if c.credits is not None and c.credits != course.credits:
        out.append(f"Credits: syllabus says {_fmt(c.credits)}, catalog says {_fmt(course.credits)}")
    if c.ects is not None and c.ects != course.ects:
        out.append(f"ECTS: syllabus says {_fmt(c.ects)}, catalog says {_fmt(course.ects)}")
    return out
