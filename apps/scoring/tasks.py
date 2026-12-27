from celery import shared_task
from django.conf import settings
from django.db import transaction

from apps.catalog.models import CourseOffering

from .snapshots import refresh_views, snapshot_all_students, snapshot_offering


@shared_task(acks_late=True, autoretry_for=(Exception,), retry_backoff=10, max_retries=3)
def refresh_scores(offering_id: int) -> int:
    """Rewrite snapshots for one offering's students, then refresh both views."""
    offering = CourseOffering.objects.select_related("course__program").filter(pk=offering_id).first()
    if offering is None:  # deleted meanwhile: nothing to do
        return 0
    count = snapshot_offering(offering)
    refresh_views()
    return count


def schedule_full_refresh() -> None:
    """Like schedule_refresh, for changes that touch every student (a term opening)."""
    if not getattr(settings, "USE_SCORE_SNAPSHOTS", True):
        return
    transaction.on_commit(lambda: refresh_all_students.delay())


@shared_task(acks_late=True, autoretry_for=(Exception,), retry_backoff=10, max_retries=3)
def refresh_all_students() -> int:
    count = snapshot_all_students()
    refresh_views()
    return count


@shared_task
def refresh_materialized_views() -> None:
    """Nightly safety net (Celery beat) and used after mapping-only changes."""
    refresh_views()


def schedule_refresh(offering_id: int) -> None:
    """Call from inside a service's atomic() block. Runs after commit, never on rollback.
    Takes the id, not the object, so the call never costs a query."""
    if not getattr(settings, "USE_SCORE_SNAPSHOTS", True):
        return
    transaction.on_commit(lambda: refresh_scores.delay(offering_id))
