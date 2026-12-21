"""Who can use Ask POlaris, and what the page gets back."""

from types import SimpleNamespace

import pytest
from django.urls import reverse

from apps.assistant import services
from apps.assistant.models import AssistantMessage
from apps.core.tests.factories import OfferingFactory

URL = reverse("assistant:ask")


@pytest.fixture
def fake_openai(monkeypatch):
    state = SimpleNamespace(calls=[])

    def create(**kwargs):
        state.calls.append(kwargs)
        return SimpleNamespace(
            output_text="Line one.\nLine <two>.",
            status="completed",
            model="gpt-5-mini",
            usage=SimpleNamespace(input_tokens=10, output_tokens=5),
        )

    monkeypatch.setattr(services, "_client", lambda: SimpleNamespace(responses=SimpleNamespace(create=create)))
    return state


def test_instructor_gets_the_exchange_back(client, elif_data, fake_openai):
    client.force_login(elif_data.instructor)
    response = client.post(URL, {"question": "How are scores computed?", "offering_id": elif_data.offering.pk})
    assert response.status_code == 200
    html = response.content.decode()
    assert "How are scores computed?" in html
    assert "Line one.<br>Line &lt;two&gt;." in html  # escaped, line breaks kept
    assert AssistantMessage.objects.get().offering == elif_data.offering


def test_head_gets_department_coverage(client_as, elif_data, fake_openai):
    client = client_as("head", program=elif_data.program)
    response = client.post(URL, {"question": "Which POs are weak?"})
    assert response.status_code == 200
    assert "department coverage for" in fake_openai.calls[0]["instructions"]


def test_student_cannot_use_it(client, elif_data, fake_openai):
    client.force_login(elif_data.student)
    response = client.post(URL, {"question": "What is my grade?"})
    assert response.status_code == 403
    assert fake_openai.calls == []


def test_anonymous_is_sent_to_login(client, db):
    response = client.post(URL, {"question": "hi"})
    assert response.status_code == 302


def test_offering_the_instructor_cannot_see_is_404(client, elif_data, fake_openai):
    client.force_login(elif_data.instructor)
    other = OfferingFactory()
    response = client.post(URL, {"question": "hi", "offering_id": other.pk})
    assert response.status_code == 404
    assert fake_openai.calls == []


def test_get_is_not_allowed(client, elif_data):
    client.force_login(elif_data.instructor)
    assert client.get(URL).status_code == 405


def test_errors_come_back_as_a_message_not_a_crash(client, elif_data, fake_openai):
    client.force_login(elif_data.instructor)
    response = client.post(URL, {"question": "  "})
    assert response.status_code == 200
    assert "Type a question" in response.content.decode()


def test_panel_shows_for_instructor_not_student(client, elif_data):
    client.force_login(elif_data.instructor)
    assert "Ask POlaris" in client.get(reverse("home"), follow=True).content.decode()
    client.force_login(elif_data.student)
    assert "Ask POlaris" not in client.get(reverse("home"), follow=True).content.decode()
