from pathlib import Path

from django import forms

from .upload import MAX_UPLOAD_BYTES, ColumnMapping, column_letter


class PublishForm(forms.Form):
    expected_changes = forms.IntegerField(min_value=0, widget=forms.HiddenInput)


class UnpublishForm(forms.Form):
    reason = forms.CharField(
        min_length=5,
        max_length=500,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Students will no longer see these grades. This reason is kept in the history.",
    )


# ---------- bulk upload (S4-03) ----------

STUDENT = "student"


class GradeUploadForm(forms.Form):
    file = forms.FileField(
        label="Gradebook file",
        help_text="CSV or Excel (.xlsx), up to 5 MB. First row = column names, one row per student.",
        widget=forms.ClearableFileInput(attrs={"accept": ".csv,.xlsx"}),
    )

    def clean_file(self):
        file = self.cleaned_data["file"]
        if Path(file.name).suffix.lower() not in {".csv", ".xlsx"}:
            raise forms.ValidationError("Upload a .csv or .xlsx file. Old .xls files: open and “Save as” .xlsx.")
        if file.size > MAX_UPLOAD_BYTES:
            raise forms.ValidationError("The file is larger than 5 MB.")
        return file  # the content is checked properly by upload.read_table


class ColumnMappingForm(forms.Form):
    """One dropdown per file column: ignore it, it's the student number, or it's assessment X."""

    def __init__(self, *args, header, assessments, mapping: ColumnMapping | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.header = list(header)
        self.assessment_ids = {a.id for a in assessments}
        choices = [("", "— ignore this column —"), (STUDENT, "Student number")]
        choices += [(str(a.id), f"{a.name} (max {a.max_score.normalize():f})") for a in assessments]
        for index, title in enumerate(self.header):
            initial = ""
            if mapping is not None:
                if mapping.student_col == index:
                    initial = STUDENT
                elif index in mapping.assessment_cols:
                    initial = str(mapping.assessment_cols[index])
            self.fields[f"col_{index}"] = forms.ChoiceField(
                label=title or f"Column {column_letter(index)}",
                choices=choices,
                required=False,
                initial=initial,
            )

    def clean(self):
        cleaned = super().clean()
        values = [cleaned.get(f"col_{i}", "") for i in range(len(self.header))]
        if values.count(STUDENT) != 1:
            raise forms.ValidationError("Choose exactly one column as “Student number”.")
        chosen = [v for v in values if v not in ("", STUDENT)]
        if len(chosen) != len(set(chosen)):
            raise forms.ValidationError("Each assessment can be matched to one column only.")
        if not chosen:
            raise forms.ValidationError("Match at least one column to an assessment.")
        if any(int(v) not in self.assessment_ids for v in chosen):
            raise forms.ValidationError("That assessment no longer exists. Reload the page.")
        return cleaned

    def to_mapping(self, previous: ColumnMapping | None = None) -> ColumnMapping:
        student_col = None
        assessment_cols: dict[int, int] = {}
        for index in range(len(self.header)):
            value = self.cleaned_data.get(f"col_{index}", "")
            if value == STUDENT:
                student_col = index
            elif value:
                assessment_cols[index] = int(value)
        fuzzy = frozenset()
        if previous is not None:  # keep the "best guess" marker only where the instructor kept our guess
            fuzzy = frozenset(c for c in previous.fuzzy_cols if previous.assessment_cols.get(c) == assessment_cols.get(c))
        return ColumnMapping(student_col, assessment_cols, fuzzy)

    def columns(self, rows):
        """(bound field, letter, first three non-empty values) per column, for the template."""
        for index in range(len(self.header)):
            samples = [row[index] for row in rows[1:] if row[index]][:3]
            yield self[f"col_{index}"], column_letter(index), samples
