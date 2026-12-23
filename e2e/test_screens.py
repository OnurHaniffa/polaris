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
from apps.catalog.models import CourseOffering, ProgramOutcome, ProgramOutcomeSet, Term
from apps.ingestion.models import IngestionJob
from apps.reports.models import ExportJob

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


def _done_export(offering, instructor):
    from django.utils import timezone

    return ExportJob.objects.create(
        kind=ExportJob.Kind.COURSE,
        fmt=ExportJob.Format.PDF,
        offering=offering,
        status=ExportJob.Status.DONE,
        file=ContentFile(b"%PDF-1.4", name="course.pdf"),
        created_by=instructor,
        finished_at=timezone.now(),
    )


def _some_history(offering, instructor):
    """A few real audit events (draft grade changes), so the history timeline has rows to show."""
    from apps.grading.services import save_grade

    final = offering.assessments.order_by("-id").first()
    for enrollment, raw in zip(offering.enrollments.order_by("id")[:4], ("71", "64.5", "EX", "88"), strict=False):
        save_grade(instructor, final, enrollment, raw)


def _grade_upload(offering, instructor):
    """A gradebook upload waiting at "match the columns": two known students, one typo, one unknown number."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.grading.services import start_grade_upload

    enrollments = list(offering.enrollments.select_related("student").order_by("id")[:2])
    lines = ["Student No,Name,Midterm I,Projct,Final"]
    lines += [f"{e.student.student_number},{e.student.get_full_name()},81,77,65" for e in enrollments]
    lines += ["2099-9999,Nobody Here,70,abc,60"]
    csv = SimpleUploadedFile("CSE311 gradebook.csv", "\n".join(lines).encode(), content_type="text/csv")
    return start_grade_upload(instructor, offering, csv)


def _check_the_file(tab):
    """From "match the columns" on to "check before saving" (the preview), the way the instructor gets there."""
    with tab.expect_navigation():
        tab.get_by_role("button", name="Check the file").click()
    tab.wait_for_load_state("networkidle")


def _open_po_drawer(tab):
    """Student profile with the "where this number comes from" drawer open (an HTMX partial)."""
    tab.locator(".pl-porow__name").first.click()
    tab.locator("#po-drawer.show .pl-po-detail").wait_for()
    tab.wait_for_timeout(400)  # let the slide-in finish


_open_po_drawer.overlay = True  # shot at viewport size: fixed layers don't stretch with a full-page shot


def _student_po(d):
    return ProgramOutcome.objects.filter(po_set__is_active=True).order_by("number").first()


def _student_course(d):
    return d["student"].enrollments.select_related("offering").order_by("-offering__term__starts_on").first().offering


def _attainment_path(d):
    po = ProgramOutcome.objects.filter(po_set__is_active=True).order_by("number").first()
    cohort = User.objects.filter(memberships__role="student").exclude(memberships__cohort_year=None)
    year = cohort.values_list("memberships__cohort_year", flat=True).order_by("memberships__cohort_year").first()
    return f"/department/attainment/{po.pk}/?by=cohort&key={year}"


# name -> function(demo) returning (role, user or None, url path[, action]). The role decides which view the sidebar
# shows for people with several roles (the demo instructor is also the head). The optional action runs on the loaded
# page before the screenshot (e.g. to open a drawer).
PAGES = {
    "login": lambda d: (None, None, "/login/"),
    "teaching": lambda d: ("instructor", d["instructor"], "/teaching/"),
    "department": lambda d: ("head", d["head"], "/department/"),
    "student-profile": lambda d: ("student", d["student"], "/me/"),
    "course-overview": lambda d: ("instructor", d["instructor"], f"/offerings/{d['offering'].pk}/"),
    "grade-sheet": lambda d: ("instructor", d["instructor"], f"/offerings/{d['offering'].pk}/grades/"),
    "syllabus-review": lambda d: ("instructor", d["instructor"], f"/ingestion/{d['job'].pk}/review/"),
    # the sweep (task 7): every other page in the new frame
    "setup": lambda d: ("instructor", d["instructor"], f"/offerings/{d['offering'].pk}/setup/"),
    "mapping": lambda d: ("instructor", d["instructor"], f"/offerings/{d['offering'].pk}/mapping/"),
    "results": lambda d: ("instructor", d["instructor"], f"/offerings/{d['offering'].pk}/results/"),
    "history": lambda d: ("instructor", d["instructor"], f"/offerings/{d['offering'].pk}/history/"),
    "grade-upload": lambda d: ("instructor", d["instructor"], f"/offerings/{d['offering'].pk}/grades/upload/"),
    "grade-upload-map": lambda d: (
        "instructor",
        d["instructor"],
        f"/offerings/{d['offering'].pk}/grades/upload/{d['upload'].pk}/map/",
    ),
    "grade-upload-preview": lambda d: (
        "instructor",
        d["instructor"],
        f"/offerings/{d['offering'].pk}/grades/upload/{d['upload'].pk}/map/",
        _check_the_file,
    ),
    "lo-form": lambda d: ("instructor", d["instructor"], f"/offerings/{d['offering'].pk}/setup/los/new/"),
    "assessment-form": lambda d: ("instructor", d["instructor"], f"/offerings/{d['offering'].pk}/setup/assessments/new/"),
    "syllabus-start": lambda d: ("instructor", d["instructor"], f"/offerings/{d['offering'].pk}/syllabus/"),
    "export-status": lambda d: ("instructor", d["instructor"], f"/exports/{d['export'].pk}/"),
    "terms": lambda d: ("head", d["head"], "/department/terms/"),
    "courses": lambda d: ("head", d["head"], "/department/courses/"),
    "offerings": lambda d: ("head", d["head"], "/department/offerings/"),
    "outcomes": lambda d: ("head", d["head"], "/department/outcomes/"),
    "po-set": lambda d: ("head", d["head"], f"/department/outcomes/sets/{ProgramOutcomeSet.objects.get(is_active=True).pk}/"),
    "term-edit": lambda d: ("head", d["head"], f"/department/terms/{d['offering'].term.pk}/edit/"),
    "enrollments": lambda d: ("head", d["head"], f"/department/offerings/{d['offering'].pk}/enrollments/"),
    "enrollment-import": lambda d: ("head", d["head"], "/department/enrollments/import/"),
    "department-history": lambda d: ("head", d["head"], "/department/history/"),
    "attainment-students": lambda d: ("head", d["head"], _attainment_path(d)),
    "po-drawer": lambda d: ("student", d["student"], "/me/", _open_po_drawer),
    "po-detail": lambda d: ("student", d["student"], f"/me/po/{_student_po(d).pk}/"),
    "student-course": lambda d: ("student", d["student"], f"/me/courses/{_student_course(d).pk}/"),
    "password-reset": lambda d: (None, None, "/password-reset/"),
}


@pytest.mark.parametrize("name", sorted(PAGES))
def test_screens(name, page: Page, live_server, make_login, browser):
    offering, instructor, head, student = _demo()
    demo = {"offering": offering, "instructor": instructor, "head": head, "student": student}
    if name == "syllabus-review":
        demo["job"] = _ready_job(offering, instructor)
    if name in ("history", "department-history"):
        _some_history(offering, instructor)
    if name.startswith("grade-upload-"):
        demo["upload"] = _grade_upload(offering, instructor)
    if name == "export-status":
        demo["export"] = _done_export(offering, instructor)
    role, user, path, *action = PAGES[name](demo)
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
            for step in action:
                step(tab)
            overlay = any(getattr(step, "overlay", False) for step in action)
            tab.screenshot(path=OUT / f"{name}-{theme}-{width}.png", full_page=not overlay)
            context.close()
