"""Who gets a completion reminder and what it lists (T2.2)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from apps.catalog.models import CourseOffering, Term
from apps.catalog.selectors import SetupStatus, setup_statuses


def pending_items(status: SetupStatus, *, require_all_published: bool) -> list[str]:
    missing = []
    if not status.has_los:
        missing.append("Add learning outcomes")
    if not status.has_assessments:
        missing.append("Add assessments")
    if status.has_los and status.has_assessments and not status.has_assessment_lo:
        missing.append("Fill the assessment → LO weights")
    if status.has_los and not status.has_lo_po:
        missing.append("Fill the LO → PO weights")
    unpublished = status.assessment_count - status.published_count
    if require_all_published and unpublished > 0:
        missing.append(f"Publish {unpublished} assessment{'s' if unpublished != 1 else ''}")
    return missing


@dataclass
class Reminder:
    instructor_id: int
    items: list[dict] = field(default_factory=list)


def build_reminders(term: Term, today: date) -> list[Reminder]:
    """One Reminder per instructor with an incomplete offering. Empty when the term isn't
    open, has no deadline, or the deadline day hasn't passed yet."""
    deadline = getattr(term, "completion_deadline", None)
    if deadline is None or today <= deadline.due_on or term.status != Term.Status.OPEN:
        return []
    offerings = list(
        CourseOffering.objects.filter(term=term)
        .select_related("course")
        .prefetch_related("instructors")
        .order_by("course__code", "section")
    )
    statuses = setup_statuses([o.pk for o in offerings])
    reminders: dict[int, Reminder] = {}
    for offering in offerings:
        missing = pending_items(statuses[offering.pk], require_all_published=deadline.require_all_published)
        if not missing:
            continue
        for instructor in offering.instructors.all():
            if not instructor.is_active:
                continue
            reminder = reminders.setdefault(instructor.pk, Reminder(instructor.pk))
            reminder.items.append(
                {"offering": offering.pk, "course": f"{offering.course.code} ({offering.section})", "missing": missing}
            )
    return list(reminders.values())
