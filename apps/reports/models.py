import secrets

from django.conf import settings
from django.db import models


class ExportJob(models.Model):
    class Kind(models.TextChoices):
        COURSE = "course", "Course report"
        DEPARTMENT = "department", "Department report"
        TRANSCRIPT = "transcript", "PO transcript"

    class Format(models.TextChoices):
        PDF = "pdf", "PDF"
        XLSX = "xlsx", "Excel"

    class Status(models.TextChoices):
        PENDING = "pending", "Waiting"
        RUNNING = "running", "Building"
        DONE = "done", "Ready"
        FAILED = "failed", "Failed"

    kind = models.CharField(max_length=12, choices=Kind.choices)
    fmt = models.CharField(max_length=4, choices=Format.choices)
    offering = models.ForeignKey("catalog.CourseOffering", null=True, blank=True, on_delete=models.CASCADE)
    program = models.ForeignKey("catalog.Program", null=True, blank=True, on_delete=models.CASCADE)
    student = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    params = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    file = models.FileField(upload_to="exports/%Y/%m/", null=True, blank=True)
    error = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.get_kind_display()} ({self.fmt}) #{self.pk}"


VERIFICATION_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I: people retype these


def new_verification_code() -> str:
    return "".join(secrets.choice(VERIFICATION_ALPHABET) for _ in range(12))


class TranscriptIssue(models.Model):
    """One downloaded PO transcript (T2.4), with a frozen copy of what was printed."""

    student = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="transcripts")
    code = models.CharField(max_length=12, unique=True, default=new_verification_code)
    payload = models.JSONField()
    issued_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-issued_at"]

    def __str__(self):
        return f"Transcript {self.display_code}"

    @property
    def display_code(self) -> str:
        return f"{self.code[:4]}-{self.code[4:8]}-{self.code[8:]}"


class CompletionDeadline(models.Model):
    """The head's deadline for a term (T2.2). One per term."""

    term = models.OneToOneField("catalog.Term", on_delete=models.CASCADE, related_name="completion_deadline")
    due_on = models.DateField()
    require_all_published = models.BooleanField(default=False)
    set_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.term}: {self.due_on}"


class ReminderPreference(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reminder_preference")
    enabled = models.BooleanField(default=True)
    changed_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user}: {'on' if self.enabled else 'off'}"


class ReminderLog(models.Model):
    instructor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    term = models.ForeignKey("catalog.Term", on_delete=models.CASCADE, related_name="+")
    sent_on = models.DateField()
    items = models.JSONField()  # [{"offering": id, "course": "CSE 311 (1)", "missing": [...]}]
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            # One email per instructor per term per day, even if beat fires twice.
            models.UniqueConstraint(fields=["instructor", "term", "sent_on"], name="one_reminder_per_day"),
        ]

    def __str__(self):
        return f"{self.instructor} · {self.sent_on}"
