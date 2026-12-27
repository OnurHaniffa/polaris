from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.paginator import Paginator
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.accounts.decorators import require_offering_access, require_role
from apps.accounts.models import User
from apps.accounts.permissions import can_view_student
from apps.catalog.models import ProgramOutcome, Term
from apps.catalog.selectors import default_report_term
from apps.core import audit
from apps.core.navigation import offering_tabs
from apps.core.programs import head_program_for
from apps.scoring.aggregates import attainment_students as attainment_students_for

from . import selectors
from .filters import DashboardFilterForm
from .forms import AttainmentOptionsForm, CompletionDeadlineForm, DepartmentFilterForm, HistoryFilterForm
from .history import describe_events
from .models import CompletionDeadline, ExportJob, ReminderLog, ReminderPreference, TranscriptIssue
from .selectors import filter_history, history_events
from .services import request_export
from .tasks import UNSUBSCRIBE_SALT


def _student_for_head(request, user_id) -> User:
    student = get_object_or_404(User, pk=user_id)
    if not can_view_student(request.user, student):
        raise Http404
    return student


@login_required
@require_role("head")
def department_student(request, user_id):
    student = _student_for_head(request, user_id)
    ctx = selectors.student_profile_context(student, viewer=request.user)
    return render(request, "reports/student_profile.html", ctx)


@login_required
@require_role("head")
def department_student_po(request, user_id, po_id):
    student = _student_for_head(request, user_id)
    ctx = selectors.po_contributions(student, po_id)
    template = "reports/po_detail.html#drawer" if request.htmx else "reports/po_detail.html"
    return render(request, template, ctx)


@login_required
@require_offering_access()
def course_results(request, offering, perms_for):
    ctx = selectors.course_results_context(offering)
    ctx["perms_for"] = perms_for
    ctx["tabs"] = offering_tabs(offering, "reports:results")
    return render(request, "reports/course_results.html", ctx)


def _selected_terms(request, program):
    """Read the term filter from the query string. Returns (terms, include_open, form).
    Shared by the dashboard and every drill-down (S6-05)."""
    form = DepartmentFilterForm(request.GET or None)
    if form.is_bound and form.is_valid():
        term = form.cleaned_data["term"] or default_report_term()
        include_open = form.cleaned_data["include_open"]
    else:
        term = default_report_term()
        include_open = False
        form = DepartmentFilterForm(initial={"term": term, "include_open": False})
    terms = Term.objects.filter(starts_on__lte=term.starts_on) if term else Term.objects.none()
    return terms, include_open, form


@login_required
@require_role("head")
def department(request):
    program = head_program_for(request)
    form = DashboardFilterForm(request.GET, program=program)
    filters = form.filters()
    ctx = selectors.department_context(
        program,
        terms=filters.terms,
        include_open_terms=not filters.closed_only,
        cohort=filters.cohort,
    )
    ctx |= {"form": form, "filters": filters}
    template = "reports/department.html#dashboard_body" if request.htmx else "reports/department.html"
    return render(request, template, ctx)


@login_required
@require_role("head")
@require_GET
def attainment_students(request, po_id):
    program = head_program_for(request)
    po = get_object_or_404(ProgramOutcome, pk=po_id, po_set__program=program)
    filters = DashboardFilterForm(request.GET, program=program).filters()
    options = AttainmentOptionsForm(request.GET or None)
    by, _target = options.values()
    key = request.GET.get("key", "")
    if not key:
        raise Http404
    rows = attainment_students_for(program, po=po, by=by, key=key, terms=filters.terms, cohort=filters.cohort)
    users = User.objects.in_bulk([r.student_id for r in rows])
    return render(
        request,
        "reports/attainment_students.html",
        {
            "po": po,
            "key": key,
            "by": by,
            "threshold": program.attainment_threshold,
            "rows": [(users[r.student_id], r) for r in rows],
        },
    )


@login_required
@require_offering_access()
@require_POST
def course_export(request, fmt, *, offering, perms_for, **_):
    if fmt not in ExportJob.Format.values:
        raise Http404
    job = request_export(request.user, kind=ExportJob.Kind.COURSE, fmt=fmt, offering=offering)
    return _export_started(request, job)


@login_required
@require_role("head")
@require_POST
def department_export(request, fmt):
    if fmt not in ExportJob.Format.values:
        raise Http404
    program = head_program_for(request)
    filters = DashboardFilterForm(request.POST, program=program).filters()
    job = request_export(request.user, kind=ExportJob.Kind.DEPARTMENT, fmt=fmt, program=program, params=filters.to_params())
    return _export_started(request, job)


@login_required
@require_role("student", "instructor", "head")
def export_status(request, export_id):
    export = selectors.export_for_user(request.user, export_id)
    if request.GET.get("download") == "1":
        if export.status != ExportJob.Status.DONE or not export.file:
            raise Http404
        return FileResponse(export.file.open("rb"), as_attachment=True, filename=Path(export.file.name).name)
    template = "reports/export_status.html#status" if request.htmx else "reports/export_status.html"
    return render(request, template, {"export": export})


def _export_started(request, job):
    job.refresh_from_db()  # in eager mode (dev, tests) the task has already run
    if request.htmx:
        return render(request, "reports/export_status.html#status", {"export": job})
    return redirect("reports:export_status", export_id=job.pk)


HISTORY_PAGE_SIZE = 50


def _history_response(request, context, scope_kwargs):
    base = history_events(request.user, **scope_kwargs)
    form = HistoryFilterForm(request.GET or None, events=base)
    events = filter_history(base, **form.values())
    page = Paginator(events, HISTORY_PAGE_SIZE).get_page(request.GET.get("page"))
    context |= {"form": form, "page": page, "rows": describe_events(page.object_list)}
    template = "reports/history.html#timeline" if request.htmx else "reports/history.html"
    return render(request, template, context)


@login_required
@require_offering_access()
def offering_history(request, *, offering, perms_for, **_):
    return _history_response(
        request,
        {
            "offering": offering,
            "perms_for": perms_for,
            "tabs": offering_tabs(offering, "reports:history"),
            "title": f"History · {offering.course.code} {offering.term.name}",
        },
        {"offering": offering},
    )


@login_required
@require_role("head")
def department_history(request):
    program = head_program_for(request)
    return _history_response(request, {"offering": None, "title": f"History · {program.code} department"}, {"program": program})


@never_cache
def verify_transcript(request, code):
    """Public on purpose: the student shares the code so a third party can check the PDF."""
    issue = get_object_or_404(TranscriptIssue, code=code.replace("-", "").upper())
    return render(request, "reports/verify.html", {"issue": issue, "p": issue.payload})


@login_required
@require_role("head")
@require_http_methods(["GET", "POST"])
def term_deadline(request, term_id):
    term = get_object_or_404(Term, pk=term_id)
    instance = CompletionDeadline.objects.filter(term=term).first()
    form = CompletionDeadlineForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        deadline = form.save(commit=False)
        deadline.term, deadline.set_by = term, request.user
        deadline.save()
        audit.record(
            request.user,
            "term.deadline",
            deadline,
            after={"due_on": deadline.due_on.isoformat(), "require_all_published": deadline.require_all_published},
        )
        messages.success(request, f"Deadline for {term.name} set to {deadline.due_on:%d %b %Y}.")
        return redirect("reports:department")
    logs = ReminderLog.objects.filter(term=term).select_related("instructor")
    # Terms are shared by all programs; a head only sees reminders to their own program's instructors.
    if not request.user.is_superuser:
        program = head_program_for(request)
        logs = logs.filter(instructor__teaching__course__program=program).distinct()
    return render(request, "reports/term_deadline.html", {"term": term, "form": form, "logs": logs[:50]})


@require_http_methods(["GET", "POST"])
def reminders_unsubscribe(request, token):
    """No login: the link comes from an email. GET only shows a button, because mail scanners
    follow links; the setting changes on POST."""
    try:
        user_id = signing.loads(token, salt=UNSUBSCRIBE_SALT, max_age=60 * 60 * 24 * 90)
    except signing.BadSignature:
        return render(request, "reports/unsubscribe.html", {"invalid": True}, status=400)
    user = get_object_or_404(User, pk=user_id)
    pref = ReminderPreference.objects.filter(user=user).first() or ReminderPreference(user=user)
    if request.method == "POST":
        pref.enabled = request.POST.get("enabled") == "1"
        pref.save()
    return render(request, "reports/unsubscribe.html", {"pref": pref})
