"""S8-04: PO transcript PDF with a verification code (T2.4)."""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.core.tests.factories import ProgramOutcomeFactory, UserFactory
from apps.core.tests.scenarios import elif_scenario
from apps.reports import exports
from apps.reports.exports import render_transcript_html, transcript_payload
from apps.reports.models import TranscriptIssue
from apps.reports.svg import radar_svg

pytestmark = pytest.mark.django_db


@pytest.fixture
def fake_pdf(monkeypatch):
    """View tests don't need Pango; test_real_transcript_pdf covers WeasyPrint."""
    monkeypatch.setattr(exports, "html_to_pdf", lambda html: b"%PDF-fake")


def test_payload_has_slide_numbers():
    s = elif_scenario()
    rows = {r["number"]: r for r in transcript_payload(s.student, s.program)["rows"]}
    assert rows[1]["display"] == "85.0"
    assert rows[2]["display"] == "82.9"
    assert rows[1]["courses"] == ["CSE 311"]


def test_po_without_evidence_shows_dash_not_zero():
    s = elif_scenario()
    ProgramOutcomeFactory(po_set=s.po_set, number=3)
    row = transcript_payload(s.student, s.program)["rows"][2]
    assert (row["score"], row["display"], row["attained"]) == (None, "—", None)


def test_html_shows_code_chart_and_verify_url():
    s = elif_scenario()
    ProgramOutcomeFactory(po_set=s.po_set, number=3)
    issue = TranscriptIssue.objects.create(student=s.student, payload=transcript_payload(s.student, s.program))
    html = render_transcript_html(issue, "https://polaris.test/verify/X/")
    assert issue.display_code in html
    assert "<svg" in html
    assert "https://polaris.test/verify/X/" in html


def test_real_transcript_pdf():
    s = elif_scenario()
    try:
        pdf, _ = exports.render_transcript_pdf(s.student, base_url="https://polaris.test")
    except (ImportError, OSError) as exc:  # WeasyPrint raises OSError when Pango is missing
        pytest.skip(f"WeasyPrint or its system libraries missing: {exc}")
    assert pdf.startswith(b"%PDF")


def test_student_downloads_pdf_and_issue_is_stored(client, fake_pdf):
    s = elif_scenario()
    client.force_login(s.student)
    response = client.get(reverse("student:transcript"))
    assert response.status_code == 200
    assert response["Content-Type"] == "application/pdf"
    issue = TranscriptIssue.objects.get(student=s.student)
    assert issue.code in response["Content-Disposition"]


def test_failed_render_keeps_no_issue(monkeypatch):
    s = elif_scenario()

    def boom(html):
        raise RuntimeError("no pango")

    monkeypatch.setattr(exports, "html_to_pdf", boom)
    with pytest.raises(RuntimeError):
        exports.render_transcript_pdf(s.student, base_url="https://polaris.test")
    assert not TranscriptIssue.objects.exists()


def test_instructor_cannot_download_a_transcript(client):
    s = elif_scenario()
    client.force_login(s.instructor)
    assert client.get(reverse("student:transcript")).status_code == 404


def test_verify_page_is_public_and_frozen(client):
    s = elif_scenario()
    issue = TranscriptIssue.objects.create(student=s.student, payload=transcript_payload(s.student, s.program))
    s.midterm.grades.update(published_score=Decimal("10"))
    response = client.get(reverse("reports:verify_transcript", kwargs={"code": issue.display_code.lower()}))
    assert response.status_code == 200
    assert "85.0" in response.content.decode()


def test_verify_unknown_code_404(client):
    url = reverse("reports:verify_transcript", kwargs={"code": "AAAA-BBBB-CCCC"})
    assert client.get(url).status_code == 404


def test_codes_are_random():
    user = UserFactory()
    first = TranscriptIssue.objects.create(student=user, payload={})
    second = TranscriptIssue.objects.create(student=user, payload={})
    assert first.code != second.code
    assert len(first.code) == 12


def test_radar_escapes_labels_and_marks_missing_values():
    svg = radar_svg(["<b>PO 1</b>", "PO 2", "PO 3"], [Decimal("85"), None, Decimal("40")], Decimal("60"))
    assert "<b>" not in svg
    assert "&lt;b&gt;" in svg
    assert 'fill="none" stroke="#1f3a93"' in svg


def test_radar_requires_three_spokes():
    with pytest.raises(ValueError):
        radar_svg(["a", "b"], [None, None], Decimal("60"))
