from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.db import connection
from django.http import Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import redirect, render
from django.urls import NoReverseMatch
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.views.i18n import set_language as django_set_language

from apps.core.programs import SESSION_KEY, programs_for

ROLE_HOME = {
    "head": ("reports:department", "catalog:offerings"),
    "instructor": ("catalog:teaching",),
    "student": ("student:profile",),
    "admin": ("catalog:offerings", "admin:index"),
}


def healthz(request):
    """Public Railway and CD health probe. Reports dependency state without error details."""
    status = {"db": "ok", "cache": "ok"}
    try:
        connection.ensure_connection()
    except Exception:  # noqa: BLE001
        status["db"] = "down"
    try:
        cache.set("healthz", "1", 5)
    except Exception:  # noqa: BLE001
        status["cache"] = "down"
    code = 200 if all(v == "ok" for v in status.values()) else 503
    return JsonResponse(status, status=code)


def set_language(request):
    supported_languages = {code for code, _ in settings.LANGUAGES}
    if request.method == "POST" and request.POST.get("language") not in supported_languages:
        return HttpResponseBadRequest("Unsupported language.")
    return django_set_language(request)


@login_required
def sentry_check(request):
    if not request.user.is_superuser:
        raise Http404
    error = RuntimeError("Sentry check: this error was raised on purpose from /ops/sentry-check/")
    try:
        import sentry_sdk

        sentry_sdk.capture_exception(error)
    except ImportError:
        pass
    return JsonResponse({"error": "Sentry check intentionally raised"}, status=500)


@login_required
@require_POST
def switch_program(request):
    program_id = request.POST.get("program", "")
    program = programs_for(request.user).filter(pk=program_id).first() if program_id.isdigit() else None
    if program is None:
        raise Http404
    request.session[SESSION_KEY] = program.pk
    next_url = request.POST.get("next") or "/"
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        next_url = "/"
    return redirect(next_url)


@login_required
def home(request):
    """Send each user to the page that fits their active role (B1 AC 1)."""
    for name in ROLE_HOME.get(request.active_role, ()):
        try:
            return redirect(name)
        except NoReverseMatch:
            continue
    return render(request, "core/welcome.html")


def styleguide(request):
    """Every component on one page, so you can check the design system by eye.
    Only exists while DEBUG is on."""
    if not settings.DEBUG:
        raise Http404
    from decimal import Decimal as D

    examples = [D("86"), D("84.95"), D("59.94"), None]
    return render(request, "core/styleguide.html", {"examples": examples, "threshold": D("60")})
