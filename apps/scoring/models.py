"""Precomputed engine results (T2.3). Written only by apps/scoring/snapshots.py."""

from django.conf import settings
from django.db import models
from django.db.models import Q


class StudentLOScore(models.Model):
    enrollment = models.ForeignKey("catalog.Enrollment", on_delete=models.CASCADE, related_name="lo_snapshots")
    learning_outcome = models.ForeignKey("outcomes.LearningOutcome", on_delete=models.CASCADE, related_name="snapshots")
    score = models.DecimalField(max_digits=30, decimal_places=20, null=True)
    coverage = models.DecimalField(max_digits=21, decimal_places=20)
    computed_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["enrollment", "learning_outcome"], name="uniq_lo_snapshot"),
        ]

    def __str__(self):
        return f"LO snapshot: enrollment {self.enrollment_id}, LO {self.learning_outcome_id}"


class StudentPOScore(models.Model):
    class Scope(models.TextChoices):
        CUMULATIVE = "cumulative", "Cumulative (now)"
        TERM = "term", "Up to and including a term"

    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="po_snapshots")
    program_outcome = models.ForeignKey("catalog.ProgramOutcome", on_delete=models.CASCADE, related_name="snapshots")
    scope = models.CharField(max_length=10, choices=Scope.choices)
    term = models.ForeignKey("catalog.Term", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    score = models.DecimalField(max_digits=30, decimal_places=20, null=True)
    coverage = models.DecimalField(max_digits=21, decimal_places=20)
    computed_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["student", "program_outcome", "scope", "term"], nulls_distinct=False, name="uniq_po_snapshot"
            ),
            models.CheckConstraint(
                condition=(Q(scope="cumulative") & Q(term__isnull=True)) | (Q(scope="term") & Q(term__isnull=False)),
                name="po_snapshot_scope_term",
            ),
        ]
        indexes = [models.Index(fields=["program_outcome", "scope", "term"], name="po_snapshot_po_idx")]

    def __str__(self):
        return f"PO snapshot: student {self.student_id}, PO {self.program_outcome_id}, {self.scope}"
