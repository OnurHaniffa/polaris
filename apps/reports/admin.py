from django.contrib import admin

from .models import ExportJob, TranscriptIssue


@admin.register(ExportJob)
class ExportJobAdmin(admin.ModelAdmin):
    list_display = ("id", "kind", "fmt", "status", "created_by", "created_at", "finished_at")
    list_filter = ("kind", "fmt", "status")


@admin.register(TranscriptIssue)
class TranscriptIssueAdmin(admin.ModelAdmin):
    list_display = ("code", "student", "issued_at")
    search_fields = ("code", "student__email", "student__student_number")
    readonly_fields = ("student", "code", "payload", "issued_at")
