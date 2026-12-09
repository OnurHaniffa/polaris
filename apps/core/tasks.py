import logging

from celery import shared_task

log = logging.getLogger(__name__)


@shared_task
def ping(message: str = "") -> str:
    """Proves the worker is alive and can import Django. Look for 'pong' in the worker log."""
    log.info("pong %s", message)
    return f"pong {message}".strip()
