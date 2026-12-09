"""Queue background work safely. Always use this instead of calling task.delay() in a service."""

from functools import partial

from django.db import transaction


def enqueue_on_commit(task, *args, **kwargs) -> None:
    """Send `task` to the worker after the current transaction commits, never before and never
    after a rollback. Outside a transaction (autocommit) it sends immediately."""
    transaction.on_commit(partial(task.delay, *args, **kwargs))
