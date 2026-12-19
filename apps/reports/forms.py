from decimal import Decimal

from django import forms

from apps.catalog.models import Term
from apps.scoring.aggregates import BY_COHORT, BY_TERM


class DepartmentFilterForm(forms.Form):
    term = forms.ModelChoiceField(
        queryset=Term.objects.exclude(status=Term.Status.PLANNED).order_by("-starts_on"),
        required=False,
        empty_label=None,
        label="Up to term",
    )
    include_open = forms.BooleanField(required=False, label="Include open terms")


class AttainmentOptionsForm(forms.Form):
    by = forms.ChoiceField(choices=[(BY_COHORT, "By cohort"), (BY_TERM, "By term")], initial=BY_COHORT, required=False)
    target = forms.IntegerField(label="Target % attaining", min_value=1, max_value=100, initial=70, required=False)

    def values(self) -> tuple[str, Decimal]:
        """Valid values or defaults. A bad query string never breaks the dashboard."""
        data = self.cleaned_data if self.is_valid() else {}
        return data.get("by") or BY_COHORT, Decimal(data.get("target") or 70)
