from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_POST

from apps.accounts.models import ProgramMembership
from apps.accounts.permissions import can_view_offering
from apps.catalog.models import CourseOffering
from apps.core.programs import head_program_for

from .services import AssistantError, ask

Role = ProgramMembership.Role
ALLOWED_ROLES = {Role.INSTRUCTOR.value, Role.HEAD.value, "admin"}  # active_role is a plain string
DEPARTMENT_ROLES = {Role.HEAD.value, "admin"}  # without an offering they get the coverage table


def _offering(request):
    raw = request.POST.get("offering_id", "").strip()
    if not raw:
        return None
    try:
        offering = CourseOffering.objects.select_related("course__program", "term").get(pk=int(raw))
    except (ValueError, CourseOffering.DoesNotExist):
        raise Http404("No offering") from None
    if not can_view_offering(request.user, offering):
        raise Http404("No offering")
    return offering


@login_required
@require_POST
def ask_view(request):
    """HTMX: one question in, one question/answer block out (appended to the chat log)."""
    if getattr(request, "active_role", None) not in ALLOWED_ROLES:
        raise PermissionDenied("Ask POlaris is for instructors and the department head.")
    offering = _offering(request)
    program = head_program_for(request) if offering is None and request.active_role in DEPARTMENT_ROLES else None
    question = request.POST.get("question", "")
    context = {"question": question.strip()}
    try:
        context["answer"] = ask(request.user, question, offering=offering, program=program).answer
    except AssistantError as exc:
        context["error"] = str(exc)
    return render(request, "assistant/_exchange.html", context)
