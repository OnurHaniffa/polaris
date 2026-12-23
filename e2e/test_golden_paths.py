"""Three golden paths in a real browser (spec §9.8). Run: uv run pytest -m e2e [--headed]"""

import datetime as dt
import re

import pytest
from playwright.sync_api import Page, expect

from apps.catalog.models import Term
from apps.core.tests.factories import (
    CourseFactory,
    EnrollmentFactory,
    MembershipFactory,
    OfferingFactory,
    ProgramFactory,
    ProgramOutcomeFactory,
    ProgramOutcomeSetFactory,
    TermFactory,
    UserFactory,
)
from apps.core.tests.scenarios import elif_scenario
from apps.grading.models import Grade

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def empty_course():
    program = ProgramFactory(code="E2E", name="End to end")
    po_set = ProgramOutcomeSetFactory(program=program, label="2023", effective_from_year=2020, is_active=True)
    for n, name in [(1, "Maths"), (2, "Problem solving")]:
        ProgramOutcomeFactory(po_set=po_set, number=n, short_name=name, description=f"{name} outcome")
    term = TermFactory(
        code="2026F", name="Fall 2026", starts_on=dt.date(2026, 9, 14), ends_on=dt.date(2027, 1, 22), status=Term.Status.OPEN
    )
    offering = OfferingFactory(course=CourseFactory(program=program, code="CSE 311", title="Software"), term=term)
    teacher = UserFactory(first_name="Can", last_name="Aydın", email="can@e2e.test")
    offering.instructors.add(teacher)
    MembershipFactory(user=teacher, program=program, role="instructor")
    students = []
    for first, last, email in [("Elif", "Yıldız", "elif@e2e.test"), ("Mert", "Kaya", "mert@e2e.test")]:
        student = UserFactory(first_name=first, last_name=last, email=email)
        MembershipFactory(user=student, program=program, role="student", cohort_year=2024)
        EnrollmentFactory(offering=offering, student=student)
        students.append(student)
    return offering, teacher, students


def save_form(page: Page, form_name: str, url_part: str):
    form = page.get_by_role("form", name=form_name)
    button = form.get_by_role("button", name="Save")
    # The fixed "Ask POlaris" launcher can sit on top of buttons near the viewport's bottom-left.
    button.evaluate("el => el.scrollIntoView({ block: 'center' })")
    with page.expect_response(lambda r: url_part in r.url and r.request.method == "POST") as response:
        button.click()
    assert response.value.status < 400


def test_instructor_sets_up_maps_grades_and_publishes(page: Page, live_server, make_login, browser):
    offering, teacher, (elif_, mert) = empty_course()
    base = f"{live_server.url}/offerings/{offering.pk}"
    make_login(page, teacher)

    # Learning outcomes
    for text in ["Design software with patterns", "Work in an agile team"]:
        page.goto(f"{base}/setup/los/new/")
        page.get_by_label("Description").fill(text)
        page.get_by_role("button", name="Add outcome").click()
        expect(page.get_by_text(text)).to_be_visible()

    # Assessments
    for name, kind, weight in [("Midterm I", "Midterm", "60"), ("Project", "Project", "40")]:
        page.goto(f"{base}/setup/assessments/new/")
        page.get_by_label("Name").fill(name)
        page.get_by_label("Kind").select_option(label=kind)
        page.get_by_label("Max score").fill("100")
        page.get_by_label("Course weight").fill(weight)
        page.get_by_role("button", name="Add assessment").click()
        expect(page.get_by_text(name).first).to_be_visible()

    # Both weight grids: the professor's example (spec §2.2)
    page.goto(f"{base}/mapping/")
    for label, value in [
        ("Midterm I to LO 1", "60"),
        ("Project to LO 1", "40"),
        ("Midterm I to LO 2", "40"),
        ("Project to LO 2", "100"),
    ]:
        page.get_by_label(label).fill(value)
    save_form(page, "Assessment to LO weights", "/mapping/assessment-lo/")
    for label, value in [("LO 1 to PO 1", "4"), ("LO 2 to PO 1", "2"), ("LO 2 to PO 2", "5")]:
        page.get_by_label(label).fill(value)
    save_form(page, "LO to PO weights", "/mapping/lo-po/")

    # Grades: each cell saves on change (HTMX); Tab triggers the change event
    page.goto(f"{base}/grades/")
    for student, assessment, value in [
        (elif_, "Midterm I", "90"),
        (elif_, "Project", "80"),
        (mert, "Midterm I", "70"),
        (mert, "Project", "65"),
    ]:
        cell = page.get_by_label(f"{student.get_full_name()}, {assessment}")
        with page.expect_response(lambda r: "/grades/cell/" in r.url) as response:
            cell.fill(value)
            cell.press("Tab")
        assert response.value.status == 200

    # Publish Midterm I through the confirmation modal
    page.on("console", lambda m: print("CONSOLE:", m.type, m.text))
    page.on("pageerror", lambda e: print("PAGEERROR:", e))
    page.on("requestfailed", lambda r: print("REQFAILED:", r.url, r.failure))
    page.wait_for_load_state("networkidle")
    page.get_by_role("button", name="Publish Midterm I").click()
    modal = page.locator(".modal.show")
    expect(modal).to_be_visible()
    modal.get_by_role("button", name="Publish").click()
    expect(page.get_by_text(re.compile(r"Midterm I published to 2 students"))).to_be_visible()

    published = Grade.objects.filter(
        assessment__offering=offering, assessment__name="Midterm I", published_score__isnull=False
    ).count()
    assert published == 2

    # The student sees the midterm, but not the unpublished project grade
    student_page = browser.new_context().new_page()
    make_login(student_page, elif_)
    student_page.goto(f"{live_server.url}/me/courses/{offering.pk}/")
    midterm_row = student_page.get_by_role("row", name=re.compile("Midterm I"))
    expect(midterm_row).to_contain_text(re.compile(r"90(\.0)?"))
    expect(student_page.get_by_role("row", name=re.compile("Project"))).to_contain_text("Not published yet")


def test_student_sees_po_profile_and_where_it_comes_from(page: Page, live_server, make_login):
    s = elif_scenario(published=True)
    make_login(page, s.student)
    page.goto(f"{live_server.url}/me/")

    expect(page.get_by_role("row", name=re.compile(r"^1 Knowledge"))).to_contain_text("85.0")
    expect(page.get_by_role("row", name=re.compile(r"^2 Problem solving"))).to_contain_text("82.9")
    expect(page.get_by_role("img", name=re.compile("Bar chart"))).to_be_visible()

    page.get_by_role("link", name="Knowledge", exact=True).click()

    lo1 = page.locator("table tr", has_text=re.compile(r"LO 1\b"))
    lo2 = page.locator("table tr", has_text=re.compile(r"LO 2\b"))
    expect(lo1.get_by_role("cell").nth(1)).to_have_text("86.0")
    expect(lo1.get_by_role("cell").nth(2)).to_have_text("4")
    expect(lo1.get_by_role("cell").nth(3)).to_have_text("67%")
    expect(lo2.get_by_role("cell").nth(1)).to_have_text("82.9")
    expect(lo2.get_by_role("cell").nth(2)).to_have_text("2")
    expect(lo2.get_by_role("cell").nth(3)).to_have_text("33%")


def test_head_exports_department_pdf(page: Page, live_server, make_login):
    s = elif_scenario(published=True)
    head = UserFactory(first_name="Deniz", last_name="Kara")
    MembershipFactory(user=head, program=s.offering.course.program, role="head")
    make_login(page, head)
    page.goto(f"{live_server.url}/department/")
    expect(page.get_by_role("button", name="Export PDF")).to_be_visible()
    page.get_by_role("button", name="Export PDF").click()
    download_link = page.get_by_role("link", name="Download PDF")
    expect(download_link).to_be_visible(timeout=30_000)
    with page.expect_download() as info:
        download_link.click()

    download = info.value
    assert download.suggested_filename.endswith(".pdf")
    with open(download.path(), "rb") as fh:
        assert fh.read(5) == b"%PDF-"
