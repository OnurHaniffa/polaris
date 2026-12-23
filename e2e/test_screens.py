"""Screenshots for design review (not a test of behaviour).

    uv run pytest -m screens -k department      # → screens/department-{light,dark}-{1440,390}.png

Seeds the small demo department, logs in as the right person through the real login form, and saves a
full-page screenshot per page × theme × width. Look at the PNGs; nothing is asserted beyond "the page loaded".
"""

from pathlib import Path

import pytest
from django.core.files.base import ContentFile
from django.core.management import call_command
from django.db.models import Count
from playwright.sync_api import Page

from apps.accounts.models import User
from apps.catalog.models import CourseOffering, Term
from apps.ingestion.models import IngestionJob

pytestmark = [pytest.mark.screens, pytest.mark.django_db(transaction=True, serialized_rollback=True)]

OUT = Path(__file__).resolve().parent.parent / "screens"
THEMES = ("light", "dark")
WIDTHS = (1440, 390)


def _demo():
    call_command("seed_demo", small=True, allow_production=True, verbosity=0)  # throwaway test database
    instructor_offering = (
        CourseOffering.objects.filter(term__status=Term.Status.OPEN, instructors__isnull=False)
        .annotate(n=Count("assessments__grades"))
        .order_by("-n")
        .first()
    )
    instructor = instructor_offering.instructors.order_by("id").first()
    head = User.objects.filter(memberships__role="head").order_by("id").first()
    student = User.objects.filter(memberships__role="student").annotate(n=Count("enrollments")).order_by("-n", "id").first()
    return instructor_offering, instructor, head, student


def _ready_job(offering, instructor):
    from apps.ingestion.tests.conftest import make_draft

    draft = make_draft()
    return IngestionJob.objects.create(
        offering=offering,
        kind=IngestionJob.Kind.SYLLABUS,
        status=IngestionJob.Status.READY,
        file=ContentFile(b"%PDF-1.4", name="syllabus.pdf"),
        original_filename="CSE 311 - Syllabus - Fall 2026.pdf",
        created_by=instructor,
        result={"draft": draft.to_json()},
        warnings=draft.warnings,
    )


# name -> function(demo) returning (role, user or None, url path). The role decides which view the sidebar shows
# for people with several roles (the demo instructor is also the head).
PAGES = {
    "login": lambda d: (None, None, "/login/"),
    "teaching": lambda d: ("instructor", d["instructor"], "/teaching/"),
    "department": lambda d: ("head", d["head"], "/department/"),
    "student-profile": lambda d: ("student", d["student"], "/me/"),
    "course-overview": lambda d: ("instructor", d["instructor"], f"/offerings/{d['offering'].pk}/"),
    "grade-sheet": lambda d: ("instructor", d["instructor"], f"/offerings/{d['offering'].pk}/grades/"),
    "syllabus-review": lambda d: ("instructor", d["instructor"], f"/ingestion/{d['job'].pk}/review/"),
}


@pytest.mark.parametrize("name", sorted(PAGES))
def test_screens(name, page: Page, live_server, make_login, browser):
    offering, instructor, head, student = _demo()
    demo = {"offering": offering, "instructor": instructor, "head": head, "student": student}
    if name == "syllabus-review":
        demo["job"] = _ready_job(offering, instructor)
    role, user, path = PAGES[name](demo)
    OUT.mkdir(exist_ok=True)
    for theme in THEMES:
        for width in WIDTHS:
            context = browser.new_context(viewport={"width": width, "height": 900})
            context.add_init_script(f"try {{ localStorage.setItem('pl-theme', '{theme}'); }} catch (e) {{}}")
            tab = context.new_page()
            if user is not None:
                make_login(tab, user)
                if role and user.memberships.values("role").distinct().count() > 1:
                    # show the sidebar in the right role for this page, the way a person would switch
                    tab.goto(f"{live_server.url}/")
                    with tab.expect_navigation():  # the switcher is hidden in a drawer on phones, so submit it directly
                        tab.evaluate(
                            "r => { const b = document.querySelector(`.pl-sidebar button[name=role][value='${r}']`);"
                            " b.form.requestSubmit(b); }",
                            role,
                        )
            response = tab.goto(f"{live_server.url}{path}")
            assert response and response.status < 400, f"{path} returned {response and response.status}"
            tab.wait_for_load_state("networkidle")
            tab.screenshot(path=OUT / f"{name}-{theme}-{width}.png", full_page=True)
            context.close()
