# apps/reports/filters.py
"""Dashboard filters (T1.6). Parsed from the query string, never stored."""
from __future__ import annotations

from dataclasses import dataclass

from django import forms

from apps.accounts.models import ProgramMembership
from apps.catalog.models import Term


@dataclass(frozen=True)
class DashboardFilters:
    term_from: Term | None
    term_to: Term | None
    cohort: int | None
    closed_only: bool
    terms: tuple[Term, ...]   # the terms that pass every filter, oldest first

    def to_params(self) -> dict[str, str]:
        """The same filters as query-string / form values. Used by export buttons and stored on ExportJob."""
        return {
            "f": "1",
            "term_from": self.term_from.code if self.term_from else "",
            "term_to": self.term_to.code if self.term_to else "",
            "cohort": str(self.cohort) if self.cohort else "",
            "closed_only": "1" if self.closed_only else "",
        }

    @property
    def label(self) -> str:
        """Human description, printed on the page and on every export."""
        if self.term_from and self.term_to:
            span = (self.term_from.name if self.term_from == self.term_to
                    else f"{self.term_from.name} – {self.term_to.name}")
        elif self.term_from or self.term_to:
            span = f"from {self.term_from.name}" if self.term_from else f"up to {self.term_to.name}"
        else:
            span = "all terms"
        cohort = f"cohort {self.cohort}" if self.cohort else "all cohorts"
        closed = "closed terms only" if self.closed_only else "including open terms"
        return f"{span} · {cohort} · {closed}"

    @classmethod
    def from_params(cls, program, params) -> DashboardFilters:
        return DashboardFilterForm(params, program=program).filters()


class DashboardFilterForm(forms.Form):
    f = forms.CharField(widget=forms.HiddenInput, required=False, initial="1")
    term_from = forms.ChoiceField(label="From term", required=False)
    term_to = forms.ChoiceField(label="To term", required=False)
    cohort = forms.ChoiceField(label="Cohort", required=False)
    closed_only = forms.BooleanField(label="Closed terms only", required=False)

    def __init__(self, data=None, *, program):
        if data is not None and "f" not in data:
            data = None                      # first visit, or a link without filters: use defaults
        super().__init__(data)
        self.program = program
        self._terms = list(Term.objects.order_by("starts_on"))
        term_choices = [(t.code, t.name) for t in self._terms]
        self.fields["term_from"].choices = term_choices
        self.fields["term_to"].choices = term_choices
        cohorts = (ProgramMembership.objects
                   .filter(program=program, role=ProgramMembership.Role.STUDENT, cohort_year__isnull=False)
                   .values_list("cohort_year", flat=True).distinct().order_by("cohort_year"))
        self.fields["cohort"].choices = [("", "All cohorts")] + [(str(y), str(y)) for y in cohorts]
        for name, value in self._defaults().items():
            self.fields[name].initial = value
        for name in ("term_from", "term_to", "cohort"):
            self.fields[name].widget.attrs["class"] = "form-select form-select-sm"
        self.fields["closed_only"].widget.attrs["class"] = "form-check-input"

    def _defaults(self) -> dict:
        if not self._terms:
            return {"term_from": "", "term_to": "", "cohort": "", "closed_only": True}
        closed = [t for t in self._terms if t.status == Term.Status.CLOSED]
        return {
            "term_from": self._terms[0].code,
            "term_to": (closed or self._terms)[-1].code,
            "cohort": "",
            "closed_only": True,
        }

    def filters(self) -> DashboardFilters:
        values = self._defaults()
        if self.is_bound and self.is_valid():
            values.update({k: self.cleaned_data[k] for k in ("term_from", "term_to", "cohort", "closed_only")})
        by_code = {t.code: t for t in self._terms}
        start, end = by_code.get(values["term_from"]), by_code.get(values["term_to"])
        if start and end and start.starts_on > end.starts_on:
            start, end = end, start
        terms = [
            t for t in self._terms
            if (start is None or t.starts_on >= start.starts_on)
            and (end is None or t.starts_on <= end.starts_on)
            and (not values["closed_only"] or t.status == Term.Status.CLOSED)
        ]
        return DashboardFilters(
            term_from=start,
            term_to=end,
            cohort=int(values["cohort"]) if values["cohort"] else None,
            closed_only=bool(values["closed_only"]),
            terms=tuple(terms),
        )