from decimal import Decimal
from html.parser import HTMLParser

import pytest
from django.core.files.base import ContentFile
from django.http import QueryDict
from django.urls import reverse

from apps.core.tests.factories import AssessmentFactory, EnrollmentFactory, GradeFactory
from apps.ingestion.models import IngestionJob
from apps.ingestion.review import (
    A_LO,
    LO_PO,
    ReviewForm,
    build_review_grids,
    cell_name,
    course_mismatches,
    review_warnings,
)
from apps.ingestion.validation import Origin, ReviewDraft

from .conftest import make_draft


def _post_from(form_draft, po_set, **overrides):
    """Build the POST a browser would send for an unchanged review page, then apply overrides."""
    data = {
        "lo-TOTAL_FORMS": str(len(form_draft.los) + 1),
        "lo-INITIAL_FORMS": str(len(form_draft.los)),
        "lo-MIN_NUM_FORMS": "0",
        "lo-MAX_NUM_FORMS": "1000",
        "as-TOTAL_FORMS": str(len(form_draft.assessments) + 1),
        "as-INITIAL_FORMS": str(len(form_draft.assessments)),
        "as-MIN_NUM_FORMS": "0",
        "as-MAX_NUM_FORMS": "1000",
    }
    for i, lo in enumerate(form_draft.los):
        data |= {f"lo-{i}-key": lo.key, f"lo-{i}-description": lo.description, f"lo-{i}-source_quote": lo.source_quote}
    for i, a in enumerate(form_draft.assessments):
        data |= {
            f"as-{i}-key": a.key,
            f"as-{i}-name": a.name,
            f"as-{i}-kind": a.kind,
            f"as-{i}-max_score": str(a.max_score),
            f"as-{i}-course_weight": str(a.course_weight),
            f"as-{i}-source_quote": a.source_quote,
        }
    a_grid, p_grid = build_review_grids(form_draft, list(po_set.outcomes.order_by("number")))
    for grid in (a_grid, p_grid):
        for row in grid.rows:
            for cell in row.cells:
                data[cell.name] = cell.value
    data.update(overrides)
    q = QueryDict(mutable=True)
    for k, v in data.items():
        q[k] = v
    return q


def test_unchanged_post_keeps_every_origin(wizard, draft):
    form = ReviewForm(draft, wizard.po_set, data=_post_from(draft, wizard.po_set))
    assert form.is_valid(), (form.cell_errors, form.non_form_errors)
    out = form.to_draft()
    assert {(c.assessment_key, c.lo_key, c.origin) for c in out.a_lo} == {
        ("a1", "l1", Origin.DERIVED),
        ("a1", "l2", Origin.DERIVED),
        ("a2", "l2", Origin.DOCUMENT),
    }
    assert {(c.lo_key, c.po_number, c.origin) for c in out.lo_po} == {
        ("l1", 1, Origin.DOCUMENT),
        ("l1", 2, Origin.AI_SUGGESTED),
        ("l2", 3, Origin.AI_SUGGESTED),
    }
    assert next(c for c in out.lo_po if c.po_number == 2).rationale == "Design trade-offs need analysis."


def test_editing_an_ai_cell_makes_it_manual_and_drops_rationale(wizard, draft):
    post = _post_from(draft, wizard.po_set, **{cell_name(LO_PO, "l1", 2): "3"})
    form = ReviewForm(draft, wizard.po_set, data=post)
    assert form.is_valid()
    cell = next(c for c in form.to_draft().lo_po if (c.lo_key, c.po_number) == ("l1", 2))
    assert (cell.weight, cell.origin, cell.rationale) == (3, Origin.MANUAL, "")


def test_clearing_a_cell_removes_the_arrow(wizard, draft):
    post = _post_from(draft, wizard.po_set, **{cell_name(A_LO, "a1", "l1"): ""})
    form = ReviewForm(draft, wizard.po_set, data=post)
    assert form.is_valid()
    assert ("a1", "l1") not in {(c.assessment_key, c.lo_key) for c in form.to_draft().a_lo}


@pytest.mark.parametrize("raw", ["0", "6", "2.5", "abc"])
def test_invalid_lo_po_cell_is_reported_and_nothing_saved(wizard, draft, raw):
    name = cell_name(LO_PO, "l2", 1)
    form = ReviewForm(draft, wizard.po_set, data=_post_from(draft, wizard.po_set, **{name: raw}))
    assert not form.is_valid()
    assert name in form.cell_errors
    a_grid, p_grid = form.grids()
    cell = next(c for row in p_grid.rows for c in row.cells if c.name == name)
    assert cell.value == raw and cell.error  # re-rendered with what the user typed


def test_deleting_an_lo_drops_its_cells_and_renumbers(wizard, draft):
    post = _post_from(draft, wizard.po_set, **{"lo-0-DELETE": "on"})
    form = ReviewForm(draft, wizard.po_set, data=post)
    assert form.is_valid()
    out = form.to_draft()
    assert [(lo.key, lo.number) for lo in out.los] == [("l2", 1)]
    assert all(c.lo_key == "l2" for c in out.a_lo + out.lo_po)


def test_new_lo_gets_a_fresh_key_and_appears_in_the_grids(wizard, draft):
    post = _post_from(draft, wizard.po_set, **{"lo-2-description": "Write tests first"})
    form = ReviewForm(draft, wizard.po_set, data=post)
    assert form.is_valid()
    out = form.to_draft()
    assert [lo.number for lo in out.los] == [1, 2, 3]
    assert out.los[2].key == "n1"
    a_grid, _ = build_review_grids(out, wizard.pos)
    assert [col.label for col in a_grid.cols] == ["LO 1", "LO 2", "LO 3"]
    assert any("LO 3 is not measured" in w for w in out.warnings)


def test_duplicate_assessment_names_are_refused(wizard, draft):
    form = ReviewForm(draft, wizard.po_set, data=_post_from(draft, wizard.po_set, **{"as-1-name": "midterm i"}))
    assert not form.is_valid()
    assert "same name" in form.non_form_errors[0]


def test_warnings_cover_weights_unmeasured_and_level():
    d = make_draft()
    d.assessments[0].course_weight = Decimal("30")
    d.lo_po[0].weight = 5
    d.course_po_levels[1] = 3
    texts = review_warnings(d)
    assert "Course weights sum to 90%, not 100%." in texts
    assert any("above the syllabus's course-level contribution (3)" in t for t in texts)


def test_course_mismatch_ignores_spacing_and_case(wizard, draft):
    wizard.offering.course.code = "cse311"
    wizard.offering.course.title = "Software Engineering"
    wizard.offering.course.credits = Decimal("3")
    wizard.offering.course.ects = Decimal("5")
    assert course_mismatches(draft, wizard.offering) == ["ECTS: syllabus says 6, catalog says 5"]


@pytest.fixture
def ready_job(wizard, draft):
    return IngestionJob.objects.create(
        offering=wizard.offering,
        kind=IngestionJob.Kind.SYLLABUS,
        status=IngestionJob.Status.READY,
        file=ContentFile(b"%PDF-1.4", name="x.pdf"),
        original_filename="cse311.pdf",
        created_by=wizard.instructor,
        result={"draft": draft.to_json()},
        warnings=draft.warnings,
    )


def test_review_page_shows_origins_and_rationale(client, wizard, ready_job):
    client.force_login(wizard.instructor)
    html = client.get(reverse("ingestion:review", args=[ready_job.pk])).content.decode()
    assert "pl-cell--ai_suggested" in html and "pl-cell--derived" in html and "pl-cell--document" in html
    assert 'title="Design trade-offs need analysis."' in html
    assert "Source in the syllabus" in html


def test_save_draft_stores_edits_but_writes_nothing_to_the_course(client, wizard, ready_job, draft):
    client.force_login(wizard.instructor)
    post = _post_from(draft, wizard.po_set, **{cell_name(LO_PO, "l1", 2): "3"})
    resp = client.post(reverse("ingestion:review", args=[ready_job.pk]), post)
    assert resp.status_code == 302
    ready_job.refresh_from_db()
    saved = ReviewDraft.from_json(ready_job.result["draft"])
    assert next(c for c in saved.lo_po if c.po_number == 2).origin == Origin.MANUAL
    assert not wizard.offering.learning_outcomes.exists()  # T1.2 AC2
    assert not wizard.offering.assessments.exists()


def test_review_of_applied_job_redirects(client, wizard, ready_job):
    IngestionJob.objects.filter(pk=ready_job.pk).update(status=IngestionJob.Status.APPLIED)
    client.force_login(wizard.instructor)
    resp = client.get(reverse("ingestion:review", args=[ready_job.pk]))
    assert resp.status_code == 302 and resp.url == reverse("ingestion:job", args=[ready_job.pk])


# ---------- the review page's layout (redesign, 24 Dec) ----------


class _ByClass(HTMLParser):
    """The text inside every element carrying `css_class`, one string per element, in page order.
    Text inside textareas counts (it is what the field shows); attributes do not."""

    VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

    def __init__(self, css_class):
        super().__init__()
        self.css_class, self.stack, self.open, self.found = css_class, [], [], []

    def handle_starttag(self, tag, attrs):
        if tag in self.VOID:
            return
        hit = self.css_class in (dict(attrs).get("class") or "").split()
        if hit:
            self.found.append([])
            self.open.append(len(self.found) - 1)
        self.stack.append(hit)

    def handle_endtag(self, tag):
        if tag not in self.VOID and self.stack and self.stack.pop():
            self.open.pop()

    def handle_data(self, data):
        for i in self.open:
            self.found[i].append(data)


def texts(html, css_class):
    parser = _ByClass(css_class)
    parser.feed(html)
    return [" ".join("".join(parts).split()) for parts in parser.found]


def _review_html(client, wizard, job):
    client.force_login(wizard.instructor)
    return client.get(reverse("ingestion:review", args=[job.pk])).content.decode()


def test_review_actions_sit_in_one_sticky_bar(client, wizard, ready_job):
    html = _review_html(client, wizard, ready_job)
    [bar] = texts(html, "pl-review-bar")
    assert "Discard" in bar and "Save draft" in bar and "Apply to course" in bar
    assert 'form="discard-form"' in html
    assert f'formaction="{reverse("ingestion:apply", args=[ready_job.pk])}"' in html


def test_apply_action_is_hidden_when_course_has_grades(client, wizard, ready_job):
    assessment = AssessmentFactory(offering=wizard.offering)
    GradeFactory(
        assessment=assessment,
        enrollment=EnrollmentFactory(offering=wizard.offering),
        score=Decimal("70"),
    )

    html = _review_html(client, wizard, ready_job)

    assert "Apply to course" not in html


def test_every_weight_shows_where_it_came_from(client, wizard, ready_job):
    html = _review_html(client, wizard, ready_job)
    ai_cells = texts(html, "pl-cell--ai_suggested")
    assert len(ai_cells) == 2 and all("AI-suggested" in t for t in ai_cells)
    assert texts(html, "pl-cell--derived") and all("Derived" in t for t in texts(html, "pl-cell--derived"))
    assert all("From the document" in t for t in texts(html, "pl-cell--document"))
    # each AI weight is listed with its chip and the model's reason
    reason = next(t for t in texts(html, "pl-ai-reason") if "LO 1 to PO 2" in t)
    assert "✦ AI-suggested" in reason and "Design trade-offs need analysis." in reason


def test_an_edited_weight_is_labelled_edited(client, wizard, draft):
    draft.lo_po[1].origin, draft.lo_po[1].rationale = Origin.MANUAL, ""  # LO 1 to PO 2, changed by the instructor
    job = IngestionJob.objects.create(
        offering=wizard.offering,
        kind=IngestionJob.Kind.SYLLABUS,
        status=IngestionJob.Status.READY,
        file=ContentFile(b"%PDF-1.4", name="x.pdf"),
        original_filename="cse311.pdf",
        created_by=wizard.instructor,
        result={"draft": draft.to_json()},
    )
    html = _review_html(client, wizard, job)
    [edited] = texts(html, "pl-cell--edited")
    assert "Edited" in edited
    assert len(texts(html, "pl-cell--ai_suggested")) == 1


def test_outcomes_and_assessments_show_their_source_quote(client, wizard, ready_job):
    html = _review_html(client, wizard, ready_job)
    first_lo = texts(html, "pl-lo")[0]
    assert "Explain design choices" in first_lo and "From the document" in first_lo
    assert "Source in the syllabus" in first_lo and "Learn design choices…" in first_lo  # read on focus
    assert 'title="Learn design choices…"' in html  # shown on hover
    midterm = next(t for t in texts(html, "pl-assessment") if "Midterm 40%" in t)
    assert "From the document" in midterm


def test_check_before_applying_comes_first(client, wizard, ready_job):
    html = _review_html(client, wizard, ready_job)
    [check] = texts(html, "pl-review-check")
    assert check.startswith("Check before applying") and "Course weights sum to 100%." in check
    assert html.index("Check before applying") < html.index('id="lo-h"')
