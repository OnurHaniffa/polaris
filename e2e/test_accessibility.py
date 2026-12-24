# e2e/test_accessibility.py
"""axe-core on the key pages (S7-07). Fails on serious/critical violations."""

import pytest
from playwright.sync_api import Page

from apps.core.tests.factories import MembershipFactory, UserFactory
from apps.core.tests.scenarios import elif_scenario

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

AXE_URL = "https://cdn.jsdelivr.net/npm/axe-core@4.10.2/axe.min.js"
RULESET = {"runOnly": {"type": "tag", "values": ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]}}


def axe_violations(page: Page) -> list[dict]:
    page.add_script_tag(url=AXE_URL)
    result = page.evaluate("async (options) => await axe.run(document, options)", RULESET)
    for v in result["violations"]:
        print(f"[{v['impact']}] {v['id']}: {v['help']} ({len(v['nodes'])} nodes) {v['helpUrl']}")
    return [v for v in result["violations"] if v["impact"] in ("serious", "critical")]


@pytest.fixture
def scenario():
    s = elif_scenario(published=True)
    s.teacher = UserFactory()
    s.offering.instructors.add(s.teacher)
    MembershipFactory(user=s.teacher, program=s.offering.course.program, role="instructor")
    s.head = UserFactory()
    MembershipFactory(user=s.head, program=s.offering.course.program, role="head")
    return s


def test_login_page(page: Page, live_server):
    page.goto(f"{live_server.url}/login/")
    assert axe_violations(page) == []


def test_student_profile(page: Page, live_server, make_login, scenario):
    make_login(page, scenario.student)
    page.goto(f"{live_server.url}/me/")
    assert axe_violations(page) == []


@pytest.mark.parametrize("path", ["grades", "mapping", "results", "history"])
def test_instructor_pages(page: Page, live_server, make_login, scenario, path):
    make_login(page, scenario.teacher)
    page.goto(f"{live_server.url}/offerings/{scenario.offering.pk}/{path}/")
    assert axe_violations(page) == []


def test_department_dashboard(page: Page, live_server, make_login, scenario):
    make_login(page, scenario.head)
    page.goto(f"{live_server.url}/department/")
    assert axe_violations(page) == []
