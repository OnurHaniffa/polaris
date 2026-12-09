from unittest import mock

import pytest
from django.db import transaction

from apps.core.jobs import enqueue_on_commit
from apps.core.tasks import ping


@pytest.mark.django_db
def test_task_is_sent_only_after_commit(django_capture_on_commit_callbacks):
    with mock.patch.object(ping, "delay") as delay:
        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            enqueue_on_commit(ping, "hello")
        delay.assert_not_called()  # still inside the transaction: nothing sent
        assert len(callbacks) == 1
        callbacks[0]()  # what Django does at COMMIT
        delay.assert_called_once_with("hello")


@pytest.mark.django_db(transaction=True)  # real transactions, so a rollback really happens
def test_rollback_sends_nothing():
    with mock.patch.object(ping, "delay") as delay:
        with pytest.raises(RuntimeError), transaction.atomic():
            enqueue_on_commit(ping, "never")
            raise RuntimeError("something failed after queueing")
        delay.assert_not_called()


def test_eager_mode_runs_tasks_inline():
    # config.settings.test sets CELERY_TASK_ALWAYS_EAGER = True
    assert ping.delay("x").get() == "pong x"
