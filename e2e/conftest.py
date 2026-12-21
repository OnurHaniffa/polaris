import os
import re

import pytest

# Playwright's sync API runs an event loop in this thread; Django would otherwise refuse ORM calls.
# Safe here: tests and the live server use separate connections and never share a transaction.
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")

PASSWORD = "e2e-Password-123"  # noqa: S105  test-only credential


@pytest.fixture(autouse=True)
def _e2e_settings(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path          # exports and uploads never touch the repo
    settings.DEBUG = False


@pytest.fixture
def make_login(live_server):
    """login(page, user): sets a known password and logs in through the real form."""
    def login(page, user):
        user.set_password(PASSWORD)
        user.save(update_fields=["password"])
        page.goto(f"{live_server.url}/login/")
        page.get_by_label(re.compile("email", re.I)).fill(user.email)
        page.get_by_label("Password", exact=True).fill(PASSWORD)
        page.get_by_role("button", name=re.compile("log in", re.I)).click()
        page.wait_for_url(lambda url: "/login/" not in url)
    return login
