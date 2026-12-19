from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_GET

from apps.accounts.decorators import require_offering_access, require_role
from apps.accounts.models import User
from apps.accounts.permissions import can_view_student, head_program_or_404
from apps.catalog.models import ProgramOutcome, Term
from apps.catalog.selectors import default_report_term
from apps.scoring.aggregates import attainment_students as attainment_students_for

from . import selectors
from .filters import DashboardFilterForm
from .forms import AttainmentOptionsForm, DepartmentFilterForm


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
    program = head_program_or_404(request.user)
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
    program = head_program_or_404(request.user)
    po = get_object_or_404(ProgramOutcome, pk=po_id, po_set__program=program)
    terms, _include_open, _form = _selected_terms(request, program)
    options = AttainmentOptionsForm(request.GET or None)
    by, _target = options.values()
    key = request.GET.get("key", "")
    if not key:
        raise Http404
    rows = attainment_students_for(program, po=po, by=by, key=key, terms=terms)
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
