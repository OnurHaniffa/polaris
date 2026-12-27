from django.utils.translation import gettext_lazy as _

from apps.core.navigation import ROLE_LABELS, nav_items_for, safe_reverse
from apps.core.programs import programs_for


def navigation(request):
    role = getattr(request, "active_role", None)
    roles = getattr(request, "available_roles", [])
    items = nav_items_for(role, request.path)
    # Teaching assistants are usually students; skipping the check for staff roles keeps their
    # pages inside the query budgets (the page itself is still reachable by its URL).
    if request.user.is_authenticated and role not in ("head", "admin", "instructor") and request.user.assisting.exists():
        url = safe_reverse("catalog:assisting")
        if url:
            items.append(
                {
                    "label": _("Courses I assist"),
                    "url": url,
                    "active": request.path.startswith(url),
                    "icon": "people",
                }
            )
    available_programs = []
    active_program = getattr(request, "active_program", None)
    if request.user.is_authenticated and role in ("head", "admin"):
        available_programs = getattr(request, "_available_programs", None)
        if available_programs is None:
            available_programs = list(programs_for(request.user))
            request._available_programs = available_programs
    return {
        "active_role": role,
        "active_role_label": ROLE_LABELS.get(role, ""),
        "available_roles": [(r, ROLE_LABELS[r]) for r in roles],
        "nav_items": items,
        "available_programs": available_programs,
        "active_program": active_program,
        "assistant_enabled": role in ("instructor", "head", "admin"),  # Ask POlaris panel
    }
