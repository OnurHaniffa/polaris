import psycopg
import pytest
from django.db import connection

from apps.core.models import AuditEvent
from apps.reports.snapshot import repeatable_read_snapshot

pytestmark = pytest.mark.django_db(transaction=True)


def _other_connection():
    sd = connection.settings_dict
    return psycopg.connect(
        dbname=sd["NAME"],
        user=sd["USER"],
        password=sd["PASSWORD"],
        host=sd["HOST"] or "localhost",
        port=sd["PORT"] or 5432,
        autocommit=True,
    )


def test_runs_at_repeatable_read():
    with repeatable_read_snapshot(), connection.cursor() as cursor:
        cursor.execute("SHOW transaction_isolation")
        assert cursor.fetchone()[0] == "repeatable read"


def test_commits_by_others_are_invisible_inside_the_snapshot():
    with repeatable_read_snapshot():
        before = AuditEvent.objects.count()
        with _other_connection() as other:
            other.execute(
                "INSERT INTO core_auditevent (action, entity_type, entity_id, created_at) "
                "VALUES ('test.insert', 'test', 1, now())"
            )
        assert AuditEvent.objects.count() == before
    assert AuditEvent.objects.count() == before + 1


def test_default_level_would_have_seen_it():
    from django.db import transaction

    with transaction.atomic():
        before = AuditEvent.objects.count()
        with _other_connection() as other:
            other.execute(
                "INSERT INTO core_auditevent (action, entity_type, entity_id, created_at) "
                "VALUES ('test.insert', 'test', 2, now())"
            )
        assert AuditEvent.objects.count() == before + 1
