"""The permission matrix (spec §3.3 table, §3.4 rule 5).

Every URL in the project × every persona is REALLY requested through the Django test
client, and the status code is compared with the expectation. Nothing here checks only
the shape of the table.

    302  anonymous user → redirected to the login page
    200  allowed
    404  not allowed, or the object is not yours (a 403 would reveal it exists)
    403  you can see it but may not change it (offering in a closed term)

A URL that is in the URLconf but not in ROWS fails `test_every_url_is_in_the_matrix`.

HOW TO ADD A URL (do this in the same PR that adds the URL):

    # an offering page, decorated @require_offering_access()
    Row("catalog:offering", "GET", READ_OFFERING, offering_kwargs("open_offering"), "open"),
    Row("catalog:offering", "GET", READ_OFFERING, offering_kwargs("closed_offering"), "closed"),

    # a write on an offering, decorated @require_offering_access(edit=True)
    Row("outcomes:lo_create", "POST", WRITE_OPEN, offering_kwargs("open_offering"), "open term"),
    Row(
    "outcomes:lo_create",
    "POST",
    WRITE_CLOSED,
    offering_kwargs("closed_offering"),
    "closed term",
),

    # a department page, decorated @require_role("head")
    Row("reports:department", "GET", DEPARTMENT),

Pick the expectation table from permission_world.py, or write a literal dict if the page
has its own rule. Every persona must be listed.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import pytest
from django.conf import settings
from django.shortcuts import resolve_url
from django.test import Client
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from apps.accounts.tests.permission_world import (
    DEPARTMENT,
    PERSONAS,
    PUBLIC,
    READ_OFFERING,
    WRITE_CLOSED,
    WRITE_OPEN,
    World,
    build_world,
)
from apps.outcomes.models import Assessment, LearningOutcome
from apps.reports.models import TranscriptIssue
from apps.reports.tasks import unsubscribe_token

# Not ours: Django's admin has its own staff-only login (tested separately below), and
# the debug toolbar only exists in DEBUG.
EXTERNAL_PREFIXES = ("admin:", "djdt:")


def _no_kwargs(world: World) -> dict:
    return {}


def offering_kwargs(attr: str) -> Callable[[World], dict]:
    """URL kwargs for a page about one of the world's offerings."""
    return lambda world: {"offering_id": getattr(world, attr).pk}


@dataclass(frozen=True)
class Row:
    name: str  # namespaced URL name, e.g. "catalog:offering"
    method: str  # "GET" or "POST"
    expect: dict  # persona → expected status code
    kwargs: Callable[[World], dict] = _no_kwargs
    scenario: str = ""  # shown in the test id, e.g. "closed term"
    query: str = ""  # e.g. "?key=x", appended to the URL

    @property
    def id(self) -> str:
        return f"{self.name}[{self.scenario}]" if self.scenario else self.name


NOWHERE = {p: 404 for p in PERSONAS}  # the style guide only exists while DEBUG is on

# "home" redirects to the active role's home page (S2-01). Students get the welcome page
# until S3-02 builds their profile.
HOME = {
    "anonymous": 302,
    "student": 302,
    "other_student": 302,
    "instructor": 302,
    "other_instructor": 302,
    "head": 302,
    "other_head": 302,
    "admin": 302,
}
# require_role("instructor", "head"); superusers always pass.
TEACHING = {
    **NOWHERE,
    "anonymous": 302,
    "instructor": 200,
    "other_instructor": 200,
    "head": 200,
    "other_head": 200,
    "admin": 200,
}

# A /department/ page about one CSE object: the EEE head gets 404 like everyone else
# outside the program (S2-03 scopes every lookup to head_program()).
CSE_OBJECT = {**DEPARTMENT, "other_head": 404}
# Student pages (S3-02): only students of the program; everyone else gets 404.
STUDENT_PAGE = {**NOWHERE, "anonymous": 302, "student": 200}
STUDENT_PROFILE = {
    **NOWHERE,
    "anonymous": 302,
    "student": 200,
    "other_student": 200,
    "admin": 200,
}


def _status(table: dict, allowed: int) -> dict:
    """Same people as `table`, but the allowed ones get `allowed` (e.g. 302 after a POST)."""
    return {p: (allowed if code == 200 else code) for p, code in table.items()}


def _transcript_code(world):
    issue, _ = TranscriptIssue.objects.get_or_create(
        student=world.users["student"],
        defaults={"payload": {"rows": []}},
    )
    return {"code": issue.code}


def _unsubscribe(world):
    return {"token": unsubscribe_token(world.users["instructor"])}


def _cse_set(world):
    return {"set_id": world.program.po_sets.get(is_active=True).pk}


def _cse_po(world):
    return {"po_id": world.program.po_sets.get(is_active=True).outcomes.first().pk}


def _term(world):
    return {"term_id": world.open_offering.term_id}


def _course(world):
    return {"course_id": world.open_offering.course_id}


def _with_lo(attr: str) -> Callable[[World], dict]:
    """An LO inside one of the world's offerings (sub-object URLs, S2-04)."""

    def kwargs(world):
        offering = getattr(world, attr)
        lo, _ = LearningOutcome.objects.get_or_create(offering=offering, number=1, defaults={"description": "Design schemas"})
        return {"offering_id": offering.pk, "lo_id": lo.pk}

    return kwargs


def _with_assessment(attr: str) -> Callable[[World], dict]:
    def kwargs(world):
        offering = getattr(world, attr)
        assessment, _ = Assessment.objects.get_or_create(offering=offering, name="Midterm I", defaults={"kind": "midterm"})
        return {"offering_id": offering.pk, "assessment_id": assessment.pk}

    return kwargs


def _grade_cell(attr: str) -> Callable[[World], dict]:
    """One grade-sheet cell: the world's student in that offering (S2-06)."""

    def kwargs(world):
        base = _with_assessment(attr)(world)
        enrollment = getattr(world, attr).enrollments.get(student=world.users["student"])
        return {**base, "enrollment_id": enrollment.pk}

    return kwargs


def _grade_upload_job(attr: str) -> Callable[[World], dict]:
    """A READY grade-upload job on that offering, with a stored dry-run report (S4-03).
    Built directly, not through the service, because the service refuses a closed term."""

    def kwargs(world):
        from apps.grading import upload
        from apps.ingestion.models import IngestionJob

        offering = getattr(world, attr)
        base = _with_assessment(attr)(world)
        rows = [["Student No", "Midterm I"], ["2026-0001", "90"]]
        mapping = upload.guess_mapping(rows[0], list(offering.assessments.all()), rows[1:])
        job = IngestionJob.objects.create(
            offering=offering,
            kind=IngestionJob.Kind.GRADES,
            file="uploads/matrix.csv",
            original_filename="matrix.csv",
            status=IngestionJob.Status.READY,
            created_by=world.users["head"],
            result={"rows": rows, "mapping": mapping.to_dict(), "report": upload.dry_run(rows, mapping, offering).to_dict()},
        )
        return {"offering_id": base["offering_id"], "job_id": job.pk}

    return kwargs


def _syllabus_job(attr: str) -> Callable[[World], dict]:
    """A PENDING syllabus job on that offering (S6-01). Built directly: the service refuses a closed term."""

    def kwargs(world):
        from apps.ingestion.models import IngestionJob

        job = IngestionJob.objects.create(
            offering=getattr(world, attr),
            kind=IngestionJob.Kind.SYLLABUS,
            file="uploads/matrix.pdf",
            original_filename="syllabus.pdf",
            created_by=world.users["head"],
        )
        return {"job_id": job.pk}

    return kwargs


def _ready_syllabus_job(attr: str) -> Callable[[World], dict]:
    """A READY syllabus job holding a one-LO, one-assessment review draft (S6-02, S6-03)."""

    def kwargs(world):
        from decimal import Decimal

        from apps.ingestion.models import IngestionJob
        from apps.ingestion.validation import DraftALO, DraftAssessment, DraftCourse, DraftLO, Origin, ReviewDraft

        draft = ReviewDraft(
            course=DraftCourse(code="CSE 311"),
            los=[DraftLO("l1", 1, "Explain design choices")],
            assessments=[DraftAssessment("a1", "Final", "final", Decimal("100"), Decimal("100"))],
            a_lo=[DraftALO("a1", "l1", Decimal("100"), Origin.DERIVED)],
            lo_po=[],
        )
        job = IngestionJob.objects.create(
            offering=getattr(world, attr),
            kind=IngestionJob.Kind.SYLLABUS,
            status=IngestionJob.Status.READY,
            file="uploads/matrix.pdf",
            original_filename="syllabus.pdf",
            created_by=world.users["head"],
            result={"draft": draft.to_json()},
        )
        return {"job_id": job.pk}

    return kwargs


def offering_rows(name, method, kwargs_for, open_expect=WRITE_OPEN, closed_expect=WRITE_CLOSED):
    """The same URL on the open and on the closed offering."""
    return [
        Row(name, method, open_expect, kwargs_for("open_offering"), "open"),
        Row(name, method, closed_expect, kwargs_for("closed_offering"), "closed"),
    ]


def _enrollment_job(world: World) -> dict:
    """A READY enrollment import job on the CSE open offering, created by the CSE head."""
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.catalog.importers import create_enrollment_import_job

    upload = SimpleUploadedFile(
        "class.csv",
        b"student_number,email,first_name,last_name,cohort_year\n2024-0001,matrix@x.edu,Ada,Lovelace,2024\n",
        content_type="text/csv",
    )
    job = create_enrollment_import_job(world.users["head"], world.open_offering, upload)
    return {"job_id": job.pk}


# Preview: CSE head and admin only. Confirm redirects (back to the enrollments page).
ENROLLMENT_JOB_CONFIRM = {**CSE_OBJECT, "head": 302, "admin": 302}


def _export_job(world: World) -> dict:
    """A pending course export owned by the instructor (S7-03). Only its creator may open it."""
    from apps.reports.models import ExportJob

    job = ExportJob.objects.create(
        kind=ExportJob.Kind.COURSE,
        fmt=ExportJob.Format.PDF,
        offering=world.open_offering,
        created_by=world.users["instructor"],
    )
    return {"export_id": job.pk}


def _export_kwargs(attr: str) -> Callable[[World], dict]:
    return lambda world: {**offering_kwargs(attr)(world), "fmt": "pdf"}


# A successful POST redirects to the export's status page.
COURSE_EXPORT = {**READ_OFFERING, "instructor": 302, "head": 302, "admin": 302}
DEPARTMENT_EXPORT = {**DEPARTMENT, "head": 302, "other_head": 302, "admin": 302}
EXPORT_OWNER_ONLY = {**NOWHERE, "anonymous": 302, "instructor": 200}


ROWS: list[Row] = [
    Row("healthz", "GET", PUBLIC),
    Row("home", "GET", HOME),
    Row("set_language", "POST", {p: 400 for p in PERSONAS}),
    Row("switch_program", "POST", {p: (302 if p == "anonymous" else 404) for p in PERSONAS}),
    Row(
        "sentry_check",
        "GET",
        {
            "anonymous": 302,
            "student": 404,
            "other_student": 404,
            "instructor": 404,
            "other_instructor": 404,
            "head": 404,
            "other_head": 404,
            "admin": 500,
        },
    ),
    Row("styleguide", "GET", NOWHERE),
    # Already logged in → sent home instead of seeing the form again.
    Row("accounts:login", "GET", {p: (200 if p == "anonymous" else 302) for p in PERSONAS}),
    Row("accounts:logout", "POST", {p: 302 for p in PERSONAS}),
    Row("accounts:switch_role", "POST", {p: 302 for p in PERSONAS}),
    # Ask POlaris: staff roles only. An empty question is answered with a message, so no model call.
    Row("assistant:ask", "POST", {**{p: 200 for p in PERSONAS}, "anonymous": 302, "student": 403, "other_student": 403}),
    # S2-09: password reset is public; a made-up token shows the "link doesn't work" page.
    Row("accounts:password_reset", "GET", PUBLIC),
    Row("accounts:password_reset_done", "GET", PUBLIC),
    Row(
        "accounts:password_reset_confirm",
        "GET",
        PUBLIC,
        lambda world: {"uidb64": "MQ", "token": "abc-123"},
        "bad token",
    ),
    Row("catalog:enrollment_import", "GET", DEPARTMENT),
    Row("catalog:enrollment_import_preview", "GET", CSE_OBJECT, _enrollment_job),
    Row("catalog:enrollment_import_confirm", "POST", ENROLLMENT_JOB_CONFIRM, _enrollment_job),
    Row("accounts:password_reset_complete", "GET", PUBLIC),
    Row("catalog:teaching", "GET", TEACHING),
    Row("catalog:assisting", "GET", {p: (302 if p == "anonymous" else 200) for p in PERSONAS}),
    Row(
        "catalog:offering_assistants",
        "GET",
        {
            "anonymous": 302,
            "student": 404,
            "other_student": 404,
            "instructor": 200,
            "other_instructor": 404,
            "head": 200,
            "other_head": 404,
            "admin": 200,
        },
        offering_kwargs("open_offering"),
        "open",
    ),
    Row("catalog:offering", "GET", READ_OFFERING, offering_kwargs("open_offering"), "open"),
    Row("catalog:offering", "GET", READ_OFFERING, offering_kwargs("closed_offering"), "closed"),
    # S2-03: department pages
    Row("catalog:terms", "GET", DEPARTMENT),
    Row("catalog:term_edit", "GET", DEPARTMENT, _term),  # one calendar for every program
    Row("catalog:term_status", "POST", _status(DEPARTMENT, 302), _term),  # no action → message
    Row("catalog:courses", "GET", DEPARTMENT),
    Row("catalog:course_edit", "GET", CSE_OBJECT, _course),
    Row("catalog:offerings", "GET", DEPARTMENT),
    Row("catalog:offering_edit", "GET", CSE_OBJECT, offering_kwargs("open_offering"), "open"),
    Row("catalog:offering_edit", "GET", CSE_OBJECT, offering_kwargs("closed_offering"), "closed"),
    Row("catalog:enrollments", "GET", CSE_OBJECT, offering_kwargs("open_offering"), "open"),
    Row("catalog:enrollments", "GET", CSE_OBJECT, offering_kwargs("closed_offering"), "closed"),
    Row("catalog:outcomes", "GET", DEPARTMENT),
    Row("catalog:po_set", "GET", CSE_OBJECT, _cse_set),
    Row("catalog:po_set_copy", "POST", _status(CSE_OBJECT, 400), _cse_set),  # empty form
    Row("catalog:po_set_activate", "POST", _status(CSE_OBJECT, 302), _cse_set),  # already active
    Row("catalog:po_edit", "GET", CSE_OBJECT, _cse_po),
    Row("catalog:po_delete", "GET", CSE_OBJECT, _cse_po),
    # S2-04: course setup. Reads work in a closed term, writes answer 403 there.
    *offering_rows("outcomes:setup", "GET", offering_kwargs, READ_OFFERING, READ_OFFERING),
    *offering_rows("outcomes:lo_create", "GET", offering_kwargs),
    *offering_rows("outcomes:lo_edit", "GET", _with_lo),
    *offering_rows("outcomes:lo_delete", "GET", _with_lo),
    *offering_rows("outcomes:lo_reorder", "POST", offering_kwargs, _status(WRITE_OPEN, 302)),
    *offering_rows("outcomes:assessment_create", "GET", offering_kwargs),
    *offering_rows("outcomes:assessment_edit", "GET", _with_assessment),
    *offering_rows("outcomes:assessment_delete", "GET", _with_assessment),
    # S8-01: an empty POST names no source → 404 for those allowed in.
    *offering_rows("outcomes:clone", "POST", offering_kwargs, _status(WRITE_OPEN, 404)),
    # S2-05: weight grids. An empty POST has no version / no cell, so the views answer 400.
    *offering_rows("outcomes:mapping", "GET", offering_kwargs, READ_OFFERING, READ_OFFERING),
    *offering_rows("outcomes:save_assessment_lo", "POST", offering_kwargs, _status(WRITE_OPEN, 400)),
    *offering_rows("outcomes:save_lo_po", "POST", offering_kwargs, _status(WRITE_OPEN, 400)),
    *offering_rows("outcomes:validate_cell", "POST", offering_kwargs, _status(WRITE_OPEN, 400)),
    # S2-06: grade sheet. An empty POST is a blank cell: nothing saved, the cell comes back.
    *offering_rows("grading:sheet", "GET", offering_kwargs, READ_OFFERING, READ_OFFERING),
    *offering_rows("grading:cell", "POST", _grade_cell),
    *offering_rows("grading:cell", "POST", _grade_cell),
    *offering_rows("grading:cell_history", "GET", _grade_cell, READ_OFFERING, READ_OFFERING),
    *offering_rows("grading:publish", "GET", _with_assessment),
    *offering_rows("grading:unpublish", "GET", _with_assessment),
    *offering_rows("grading:upload", "GET", offering_kwargs),
    *offering_rows("ingestion:start", "GET", offering_kwargs),
    *offering_rows("ingestion:start_obs", "POST", offering_kwargs, _status(WRITE_OPEN, 400)),
    *offering_rows("ingestion:job", "GET", _syllabus_job),
    *offering_rows("ingestion:status", "GET", _syllabus_job),
    *offering_rows("ingestion:review", "GET", _ready_syllabus_job),
    # Apply with an empty POST is an invalid review form: the page comes back with 422.
    *offering_rows("ingestion:apply", "POST", _ready_syllabus_job, _status(WRITE_OPEN, 422)),
    # Discard redirects back to the offering page.
    *offering_rows("ingestion:discard", "POST", _syllabus_job, _status(WRITE_OPEN, 302)),
    *offering_rows("grading:upload_map", "GET", _grade_upload_job),
    *offering_rows("grading:upload_preview", "GET", _grade_upload_job),
    # Confirm redirects: to the sheet when it saved, back to the preview when the file has errors.
    *offering_rows("grading:upload_confirm", "POST", _grade_upload_job, _status(WRITE_OPEN, 302)),
    # S3-02: student pages
    Row("student:profile", "GET", STUDENT_PROFILE),
    Row("student:po_detail", "GET", STUDENT_PAGE, _cse_po),
    Row("student:course", "GET", STUDENT_PAGE, offering_kwargs("open_offering"), "open"),
    # other_student's program has no PO set and admin is no student → 404.
    Row("student:transcript", "GET", STUDENT_PAGE),
    Row("reports:verify_transcript", "GET", PUBLIC, _transcript_code),
    # S3-02 / S3-03: department + results
    Row(
        "reports:department_student",
        "GET",
        CSE_OBJECT,
        lambda world: {"user_id": world.users["student"].pk},
    ),
    Row(
        "reports:department_student_po",
        "GET",
        CSE_OBJECT,
        lambda world: {**_cse_po(world), "user_id": world.users["student"].pk},
    ),
    Row(
        "reports:attainment_students",
        "GET",
        CSE_OBJECT,
        _cse_po,
        query="?key=2024",
    ),
    Row("reports:department", "GET", DEPARTMENT),
    Row("reports:results", "GET", READ_OFFERING, offering_kwargs("open_offering"), "open"),
    Row("reports:results", "GET", READ_OFFERING, offering_kwargs("closed_offering"), "closed"),
    Row("reports:course_export", "POST", COURSE_EXPORT, _export_kwargs("open_offering"), "open"),
    Row("reports:course_export", "POST", COURSE_EXPORT, _export_kwargs("closed_offering"), "closed"),
    Row("reports:department_export", "POST", DEPARTMENT_EXPORT, lambda world: {"fmt": "pdf"}),
    Row("reports:export_status", "GET", EXPORT_OWNER_ONLY, _export_job),
    Row("reports:export_status", "GET", EXPORT_OWNER_ONLY, _export_job),
    # S8-03: reminders
    Row("reports:term_deadline", "GET", DEPARTMENT, _term),
    Row("reports:reminders_unsubscribe", "GET", PUBLIC, _unsubscribe),
    # S7-05: audit history
    *offering_rows("reports:history", "GET", offering_kwargs, READ_OFFERING, READ_OFFERING),
    Row("reports:department_history", "GET", DEPARTMENT),
]


# --------------------------------------------------------------------------- the matrix


@pytest.fixture
def world(db, monkeypatch) -> World:
    # The matrix checks access, not PDF rendering (which needs Pango).
    monkeypatch.setattr("apps.reports.exports.html_to_pdf", lambda html: b"%PDF-fake")
    return build_world()


@pytest.mark.parametrize("persona", PERSONAS)
@pytest.mark.parametrize("row", ROWS, ids=lambda r: r.id)
def test_url_role_matrix(world, row, persona):
    client = Client()
    user = world.users[persona]
    if user is not None:
        client.force_login(user)

    url = reverse(row.name, kwargs=row.kwargs(world)) + row.query
    response = getattr(client, row.method.lower())(url)

    expected = row.expect[persona]
    assert response.status_code == expected, f"{row.method} {url} as {persona}: expected {expected}, got {response.status_code}"
    if expected == 302 and persona == "anonymous":
        assert response["Location"].startswith(resolve_url(settings.LOGIN_URL)), (
            f"{url}: anonymous users must be sent to the login page"
        )


# --------------------------------------------------------------- the matrix stays complete


def iter_url_names(patterns, namespace=""):
    """Every route in the URLconf as a namespaced name. Unnamed routes get a marker."""
    for pattern in patterns:
        if isinstance(pattern, URLResolver):
            inner = f"{namespace}{pattern.namespace}:" if pattern.namespace else namespace
            yield from iter_url_names(pattern.url_patterns, inner)
        elif isinstance(pattern, URLPattern):
            yield (f"{namespace}{pattern.name}" if pattern.name else f"{namespace}<unnamed: {pattern.pattern}>")


def project_url_names() -> set[str]:
    names = set(iter_url_names(get_resolver().url_patterns))
    return {n for n in names if not n.startswith(EXTERNAL_PREFIXES)}


def test_every_url_is_in_the_matrix():
    missing = project_url_names() - {row.name for row in ROWS}
    assert not missing, (
        "These URLs are not in the permission matrix. Add a Row for each one in "
        f"apps/accounts/tests/test_permission_matrix.py (unnamed routes need a name first): "
        f"{sorted(missing)}"
    )


def test_matrix_has_no_stale_rows():
    stale = {row.name for row in ROWS} - project_url_names()
    assert not stale, f"Rows for URLs that no longer exist: {sorted(stale)}"


@pytest.mark.parametrize("row", ROWS, ids=lambda r: r.id)
def test_every_row_covers_every_persona(row):
    assert set(row.expect) == set(PERSONAS)


# ------------------------------------------------------------------------ Django's admin


@pytest.mark.parametrize(
    ("persona", "expected"),
    [("anonymous", 302), ("student", 302), ("head", 302), ("admin", 200)],
)
def test_django_admin_is_staff_only(world, persona, expected):
    client = Client()
    if world.users[persona] is not None:
        client.force_login(world.users[persona])
    assert client.get(reverse("admin:index")).status_code == expected
