from decimal import Decimal

from django import forms

from apps.accounts.models import User
from apps.catalog.models import Term
from apps.scoring.aggregates import BY_COHORT, BY_TERM

from .history import KIND_CHOICES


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


class HistoryFilterForm(forms.Form):
    kind = forms.ChoiceField(label="Type", choices=KIND_CHOICES, required=False)
    actor = forms.ChoiceField(label="Person", required=False)

    def __init__(self, data=None, *, events):
        super().__init__(data)
        people = User.objects.filter(pk__in=events.order_by().values("actor_id")).order_by("last_name", "first_name")
        self.fields["actor"].choices = [("", "Everyone")] + [(str(u.pk), u.get_full_name() or u.email) for u in people]
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-select form-select-sm"

    def values(self) -> dict:
        """kind / actor for history_events(); invalid input means 'no filter'."""
        if self.is_bound and self.is_valid():
            return {"kind": self.cleaned_data["kind"] or None, "actor": self.cleaned_data["actor"] or None}
        return {"kind": None, "actor": None}
