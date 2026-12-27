from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django_htmx.http import HttpResponseClientRedirect

from apps.accounts.decorators import require_offering_access
from apps.catalog.models import Enrollment
from apps.core.navigation import offering_tabs
from apps.ingestion.models import IngestionJob
from apps.outcomes.models import Assessment
from apps.reports.history import describe_events
from apps.reports.selectors import grade_history

from . import selectors, services
from .forms import ColumnMappingForm, GradeUploadForm, PublishForm, UnpublishForm
from .selectors import SheetCell
from .upload import ColumnMapping, DryRunReport


@login_required
@require_GET
@require_offering_access(allow_assistants=True)
def sheet(request, *, offering, perms_for, **_):
    data = selectors.grade_sheet(offering)
    return render(
        request,
        "grading/sheet.html",
        {
            "offering": offering,
            "perms_for": perms_for,
            "tabs": offering_tabs(offering, "grading:sheet"),
            "sheet": data,
        },
    )


@login_required
@require_POST
@require_offering_access(edit=True, allow_assistants=True)
def cell(request, *, offering, perms_for, assessment_id, enrollment_id, **_):
    assessment = get_object_or_404(Assessment, pk=assessment_id, offering=offering)
    enrollment = get_object_or_404(
        Enrollment.objects.select_related("student"),
        pk=enrollment_id,
        offering=offering,
        status=Enrollment.Status.ENROLLED,
    )
    raw = request.POST.get("value", "")
    ctx = {"offering": offering, "perms_for": perms_for}
    try:
        grade = services.save_grade(request.user, assessment, enrollment, raw)
    except ValidationError as exc:
        current = assessment.grades.filter(enrollment=enrollment).first()
        ctx |= {
            "cell": SheetCell(assessment, enrollment, current),
            "error": " ".join(exc.messages),
            "raw": raw,
        }
        # 200, not 422: HTMX 2 does not swap 4xx responses by default,
        # and we want the red cell shown.
        return HttpResponse(render_to_string("grading/sheet.html#cell", ctx, request))

    ctx |= {"cell": SheetCell(assessment, enrollment, grade), "saved": True}
    html = render_to_string("grading/sheet.html#cell", ctx, request)
    html += render_to_string(
        "grading/sheet.html#col_status",
        {
            "column": selectors.column_for(assessment),
            "oob": True,
            "offering": offering,
            "perms_for": perms_for,  # S3-01 puts the Publish button in this partial
        },
        request,
    )
    return HttpResponse(html)


def _back_to_sheet(request, offering):
    url = reverse("grading:sheet", kwargs={"offering_id": offering.id})
    return HttpResponseClientRedirect(url) if request.htmx else redirect(url)


def _publish_message(assessment, result) -> str:
    parts = [f"{assessment.name} published to {result.published + result.excused} students."]
    if result.excused:
        parts.append(f"{result.excused} excused.")
    if result.skipped_missing:
        parts.append(f"{result.skipped_missing} had no grade and were skipped (not counted as zero).")
    return " ".join(parts)


@login_required
@require_http_methods(["GET", "POST"])
@require_offering_access(edit=True)
def publish(request, *, offering, perms_for, assessment_id, **_):
    if not perms_for.can_publish:
        raise Http404
    assessment = get_object_or_404(Assessment, pk=assessment_id, offering=offering)

    if request.method == "POST":
        form = PublishForm(request.POST)
        if form.is_valid():
            try:
                result = services.publish_assessment(
                    request.user,
                    assessment,
                    expected_changes=form.cleaned_data["expected_changes"],
                )
            except ValidationError as exc:
                messages.error(request, " ".join(exc.messages))
            else:
                messages.success(request, _publish_message(assessment, result))
        else:
            messages.error(request, "The publish form was incomplete. Please try again.")
        return _back_to_sheet(request, offering)

    preview = selectors.publish_preview(assessment)
    return render(
        request,
        "grading/publish_modal.html",
        {
            "offering": offering,
            "preview": preview,
            "form": PublishForm(initial={"expected_changes": preview.changes}),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
@require_offering_access(edit=True)
def unpublish(request, *, offering, perms_for, assessment_id, **_):
    if not perms_for.can_publish:
        raise Http404
    assessment = get_object_or_404(Assessment, pk=assessment_id, offering=offering)
    form = UnpublishForm(request.POST or None)

    if request.method == "POST" and form.is_valid():
        try:
            hidden = services.unpublish_assessment(request.user, assessment, reason=form.cleaned_data["reason"])
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.warning(request, f"{assessment.name} unpublished. {hidden} grades are hidden from students again.")
            return _back_to_sheet(request, offering)

    return render(
        request,
        "grading/unpublish_modal.html",
        {
            "offering": offering,
            "assessment": assessment,
            "form": form,
        },
    )


# ---------- bulk upload (S4-03): upload -> match columns -> check -> confirm ----------


def _grade_job(offering, job_id):
    """A grade-upload job of THIS offering, or 404 (never another course's job)."""
    return get_object_or_404(IngestionJob, pk=job_id, offering=offering, kind=IngestionJob.Kind.GRADES)


def _upload_ctx(offering, perms_for, **extra):
    return {"offering": offering, "perms_for": perms_for, "tabs": offering_tabs(offering, "grading:sheet"), **extra}


@login_required
@require_http_methods(["GET", "POST"])
@require_offering_access(edit=True)
def upload(request, *, offering, perms_for, **_):
    form = GradeUploadForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            job = services.start_grade_upload(request.user, offering, form.cleaned_data["file"])
        except ValidationError as exc:
            form.add_error("file", exc)
        else:
            return redirect("grading:upload_map", offering_id=offering.pk, job_id=job.pk)
    recent = offering.ingestion_jobs.filter(kind=IngestionJob.Kind.GRADES).select_related("created_by")[:5]
    return render(request, "grading/upload.html", _upload_ctx(offering, perms_for, form=form, recent=recent))


@login_required
@require_http_methods(["GET", "POST"])
@require_offering_access(edit=True)
def upload_map(request, *, offering, perms_for, job_id, **_):
    job = _grade_job(offering, job_id)
    if job.status == IngestionJob.Status.APPLIED:
        return redirect("grading:upload_preview", offering_id=offering.pk, job_id=job.pk)
    rows = job.result["rows"]
    guessed = ColumnMapping.from_dict(job.result["mapping"])
    form = ColumnMappingForm(request.POST or None, header=rows[0], assessments=list(offering.assessments.all()), mapping=guessed)
    if request.method == "POST" and form.is_valid():
        try:
            services.set_upload_mapping(request.user, job, form.to_mapping(previous=guessed))
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            return redirect("grading:upload_preview", offering_id=offering.pk, job_id=job.pk)
    return render(
        request,
        "grading/upload_map.html",
        _upload_ctx(
            offering,
            perms_for,
            job=job,
            form=form,
            columns=list(form.columns(rows)),
            fuzzy_cols=guessed.fuzzy_cols,
            row_count=len(rows) - 1,
        ),
    )


@login_required
@require_GET
@require_offering_access(edit=True)
def upload_preview(request, *, offering, perms_for, job_id, **_):
    job = _grade_job(offering, job_id)
    if "report" not in (job.result or {}):
        return redirect("grading:upload_map", offering_id=offering.pk, job_id=job.pk)
    report = DryRunReport.from_dict(job.result["report"])
    return render(
        request,
        "grading/upload_preview.html",
        _upload_ctx(
            offering,
            perms_for,
            job=job,
            report=report,
            summary=report.summary(),
            applied=job.result.get("applied"),
            visible_changes=[c for c in report.changes if c.kind != "unchanged"][:300],
        ),
    )


@login_required
@require_offering_access(edit=True)
@require_POST  # innermost: the access check runs first, so a student never learns this URL exists
def upload_confirm(request, *, offering, perms_for, job_id, **_):
    job = _grade_job(offering, job_id)
    try:
        result = services.apply_grade_upload(request.user, job, skip_invalid=request.POST.get("skip_invalid") == "on")
    except ValidationError as exc:
        messages.error(request, " ".join(exc.messages))
        return redirect("grading:upload_preview", offering_id=offering.pk, job_id=job.pk)
    messages.success(
        request,
        f"Saved {result.created} new and {result.updated} changed draft grades from {job.original_filename}. "
        "Nothing is published yet: publish each assessment when you're ready.",
    )
    return redirect("grading:sheet", offering_id=offering.pk)


@login_required
@require_offering_access()
def cell_history(request, assessment_id, enrollment_id, *, offering, perms_for, **_):
    assessment = get_object_or_404(Assessment, pk=assessment_id, offering=offering)
    enrollment = get_object_or_404(Enrollment.objects.select_related("student"), pk=enrollment_id, offering=offering)
    rows = describe_events(grade_history(request.user, assessment, enrollment))
    return render(request, "grading/cell_history.html", {"assessment": assessment, "enrollment": enrollment, "rows": rows})
