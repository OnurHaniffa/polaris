"""Readable audit timeline rows (T1.4). Read-only; never writes AuditEvent."""

from dataclasses import dataclass
from functools import reduce
from operator import or_

from django.db.models import Q

from apps.core.models import AuditEvent
from apps.grading.models import Grade
from apps.outcomes.models import Assessment

KINDS: dict[str, tuple[str, ...]] = {
    "grades": ("grade.",),
    "publish": ("assessment.publish", "assessment.unpublish"),
    "weights": ("assessment_lo.", "lo_po."),
    "setup": (
        "lo.",
        "assessment.create",
        "assessment.update",
        "assessment.delete",
        "syllabus.",
        "offering.",
        "enrollment.",
        "term.",
        "po.",
        "po_set.",
        "course.",
    ),
}
KIND_CHOICES = [
    ("", "All changes"),
    ("grades", "Grades"),
    ("publish", "Publishing"),
    ("weights", "Weights"),
    ("setup", "Course setup"),
]

ACTION_LABELS = {
    "grade.create": "Grade entered",
    "grade.update": "Grade changed",
    "grade.upload": "Grade uploaded from file",
    "assessment.publish": "Assessment published",
    "assessment.unpublish": "Assessment unpublished",
    "assessment.create": "Assessment added",
    "assessment.update": "Assessment edited",
    "assessment.delete": "Assessment deleted",
    "lo.create": "Learning outcome added",
    "lo.update": "Learning outcome edited",
    "lo.delete": "Learning outcome deleted",
    "lo.reorder": "Learning outcomes reordered",
    "assessment_lo.update": "Assessment → LO weights saved",
    "lo_po.update": "LO → PO weights saved",
    "lo_po.accept": "AI-suggested PO weights accepted",
    "syllabus.apply": "Setup applied from syllabus",
    "offering.clone": "Setup copied from another term",
    "term.status": "Term status changed",
    "term.deadline": "Completion deadline set",
}
MAX_LISTED_CHANGES = 6


def kind_filter(kind: str) -> Q:
    prefixes = KINDS[kind]
    return reduce(or_, (Q(action__startswith=p) for p in prefixes))


def label_for(action: str) -> str:
    return ACTION_LABELS.get(action) or action.replace(".", " ").replace("_", " ").capitalize()


@dataclass(frozen=True)
class Change:
    field: str
    before: str
    after: str


@dataclass(frozen=True)
class EventView:
    event: AuditEvent
    label: str
    subject: str
    changes: tuple[Change, ...]
    summary: str | None  # set instead of `changes` when too many values changed


def _show(value) -> str:
    if value is None or value == "":
        return "—"
    if value is True:
        return "yes"
    if value is False:
        return "no"
    return str(value)


def _diff(before, after) -> tuple[tuple[Change, ...], str | None]:
    if not isinstance(before, dict) and not isinstance(after, dict):
        return (), None
    b, a = before or {}, after or {}
    keys = [k for k in dict.fromkeys([*b, *a]) if b.get(k) != a.get(k)]
    if len(keys) > MAX_LISTED_CHANGES:
        return (), f"{len(keys)} values changed"
    return tuple(Change(k.replace("_", " "), _show(b.get(k)), _show(a.get(k))) for k in keys), None


def describe_events(events) -> list[EventView]:
    """Rows for one page of events. Two extra queries at most, whatever the page size."""
    events = list(events)
    grade_ids = {e.entity_id for e in events if e.entity_type == "grade"}
    assessment_ids = {e.entity_id for e in events if e.entity_type == "assessment"}
    grades = (
        {g.pk: g for g in Grade.objects.filter(pk__in=grade_ids).select_related("assessment", "enrollment__student")}
        if grade_ids
        else {}
    )
    assessments = dict(Assessment.objects.filter(pk__in=assessment_ids).values_list("pk", "name")) if assessment_ids else {}

    rows = []
    for e in events:
        if e.entity_type == "grade" and e.entity_id in grades:
            g = grades[e.entity_id]
            subject = f"{g.enrollment.student.get_full_name()} · {g.assessment.name}"
        elif e.entity_type == "assessment" and e.entity_id in assessments:
            subject = assessments[e.entity_id]
        elif e.offering_id is not None:
            subject = e.offering.course.code
        else:
            subject = f"{e.entity_type.replace('_', ' ')} #{e.entity_id}"
        changes, summary = _diff(e.before, e.after)
        rows.append(EventView(event=e, label=label_for(e.action), subject=subject, changes=changes, summary=summary))
    return rows
