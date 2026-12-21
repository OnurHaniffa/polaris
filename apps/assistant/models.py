from decimal import Decimal

from django.db import models


class AssistantMessage(models.Model):
    """One question to Ask POlaris and its answer. Also what the daily limit counts."""

    user = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="assistant_messages")
    # The page the question was asked on: an offering, or none (general / department page).
    offering = models.ForeignKey("catalog.CourseOffering", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    question = models.TextField()
    answer = models.TextField()
    model = models.CharField(max_length=64, blank=True)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=8, decimal_places=4, default=Decimal("0"))
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["user", "created_at"])]

    def __str__(self):
        return f"{self.user} · {self.question[:40]}"
