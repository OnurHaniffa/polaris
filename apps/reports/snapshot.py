"""One consistent view of the database for multi-query reads (spec §5.6)."""

from contextlib import contextmanager

from django.db import connection, transaction


@contextmanager
def repeatable_read_snapshot():
    """Run the block in a REPEATABLE READ transaction. If we're already inside a transaction
    (a caller's atomic(), or a normal pytest-django test) the level can't change any more,
    so we just run inside a savepoint."""
    if connection.in_atomic_block:
        with transaction.atomic():
            yield
        return
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        yield
