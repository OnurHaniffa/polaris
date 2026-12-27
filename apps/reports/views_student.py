from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render

from apps.accounts.decorators import require_role
from apps.catalog.models import Enrollment, ProgramOutcomeSet

from . import selectors
from .exports import render_transcript_pdf


@login_required
@require_role("student")
def profile(request):
    ctx = selectors.student_profile_context(request.user, viewer=request.user)
    return render(request, "reports/student_profile.html", ctx)


@login_required
@require_role("student")
def po_detail(request, po_id):
    ctx = selectors.po_contributions(request.user, po_id)
    ctx["back_url_name"] = "student:profile"
    template = "reports/po_detail.html#drawer" if request.htmx else "reports/po_detail.html"
    return render(request, template, ctx)


@login_required
@require_role("student")
def course(request, offering_id):
    enrollment = get_object_or_404(
        Enrollment.objects.select_related("offering__course", "offering__term", "student"),
        offering_id=offering_id,
        student=request.user,
    )
    return render(request, "reports/student_course.html", selectors.student_course_context(enrollment))


@login_required
@require_role("student")
def transcript(request):
    if selectors.student_program(request.user) is None:  # e.g. a superuser
        raise Http404
    try:
        pdf, issue = render_transcript_pdf(request.user, base_url=request.build_absolute_uri("/").rstrip("/"))
    except ProgramOutcomeSet.DoesNotExist as exc:
        raise Http404 from exc
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="po-transcript-{issue.code}.pdf"'
    response["Cache-Control"] = "private, no-store"
    return response
