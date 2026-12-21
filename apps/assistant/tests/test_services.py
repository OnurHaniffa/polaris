"""The assistant call, with a fake OpenAI client: what is sent, what is stored, and what can go wrong."""

from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace

import httpx2  # the HTTP library the OpenAI SDK is built on
import openai
import pytest
from django.conf import settings
from django.utils import timezone

from apps.assistant import services
from apps.assistant.guide import GUIDE
from apps.assistant.models import AssistantMessage
from apps.assistant.services import DAILY_QUESTION_LIMIT, NOT_CONFIGURED, UNAVAILABLE, AssistantError, ask
from apps.core.tests.factories import UserFactory

REQUEST = httpx2.Request("POST", "https://api.openai.com/v1/responses")


def reply(text="PO 2 is only covered by CSE 311.", status="completed"):
    return SimpleNamespace(
        output_text=text,
        status=status,
        model="gpt-5-mini-2025-08-07",
        usage=SimpleNamespace(input_tokens=4000, output_tokens=500),
    )


@pytest.fixture
def fake_openai(monkeypatch):
    state = SimpleNamespace(calls=[], answer=reply())

    def create(**kwargs):
        state.calls.append(kwargs)
        if isinstance(state.answer, Exception):
            raise state.answer
        return state.answer

    monkeypatch.setattr(services, "_client", lambda: SimpleNamespace(responses=SimpleNamespace(create=create)))
    return state


def test_question_is_sent_with_guide_and_page_data(elif_data, fake_openai):
    message = ask(elif_data.instructor, "Which PO is weakest here?", offering=elif_data.offering)

    [call] = fake_openai.calls
    assert call["model"] == settings.OPENAI_MODEL
    assert call["reasoning"] == {"effort": "low"}
    assert GUIDE in call["instructions"]
    assert "CSE 311 Software Engineering" in call["instructions"]  # the page's data
    assert call["input"][-1] == {"role": "user", "content": "Which PO is weakest here?"}
    assert message.answer == "PO 2 is only covered by CSE 311."


def test_exchange_is_stored_with_tokens_and_cost(elif_data, fake_openai):
    message = ask(elif_data.instructor, "Explain coverage", offering=elif_data.offering)
    message.refresh_from_db()
    assert message.user == elif_data.instructor
    assert message.offering == elif_data.offering
    assert message.question == "Explain coverage"
    assert (message.input_tokens, message.output_tokens) == (4000, 500)
    assert message.cost_usd == Decimal("0.0020")  # 4000 × $0.25/M + 500 × $2/M


def test_follow_ups_carry_recent_history_from_the_same_page(elif_data, fake_openai):
    ask(elif_data.instructor, "First question", offering=elif_data.offering)
    ask(elif_data.instructor, "Unrelated page", offering=None)
    ask(elif_data.instructor, "Follow-up", offering=elif_data.offering)

    history = fake_openai.calls[-1]["input"]
    assert history == [
        {"role": "user", "content": "First question"},
        {"role": "assistant", "content": "PO 2 is only covered by CSE 311."},
        {"role": "user", "content": "Follow-up"},
    ]


def test_history_is_capped_at_three_exchanges(elif_data, fake_openai):
    for i in range(5):
        ask(elif_data.instructor, f"q{i}", offering=elif_data.offering)
    ask(elif_data.instructor, "last", offering=elif_data.offering)

    questions = [m["content"] for m in fake_openai.calls[-1]["input"] if m["role"] == "user"]
    assert questions == ["q2", "q3", "q4", "last"]


def test_exchanges_older_than_two_hours_start_a_fresh_conversation(elif_data, fake_openai):
    ask(elif_data.instructor, "old", offering=elif_data.offering)
    AssistantMessage.objects.filter(question="old").update(created_at=timezone.now() - timedelta(hours=3))
    ask(elif_data.instructor, "new", offering=elif_data.offering)

    assert fake_openai.calls[-1]["input"] == [{"role": "user", "content": "new"}]


def test_daily_limit(elif_data, fake_openai):
    user = UserFactory()
    for _ in range(DAILY_QUESTION_LIMIT):
        AssistantMessage.objects.create(user=user, question="q", answer="a")
    with pytest.raises(AssistantError, match="questions in the last 24 hours"):
        ask(user, "one more")
    assert fake_openai.calls == []


def test_blank_question_is_rejected(fake_openai, db):
    with pytest.raises(AssistantError, match="Type a question"):
        ask(UserFactory(), "   ")
    assert fake_openai.calls == []


@pytest.mark.parametrize(
    "error",
    [
        openai.OpenAIError("api_key must be set"),
        openai.AuthenticationError("bad key", response=httpx2.Response(401, request=REQUEST), body=None),
        openai.NotFoundError("no model", response=httpx2.Response(404, request=REQUEST), body=None),
    ],
)
def test_configuration_problems_say_not_configured(fake_openai, db, error):
    fake_openai.answer = error
    with pytest.raises(AssistantError, match=NOT_CONFIGURED):
        ask(UserFactory(), "hello")
    assert AssistantMessage.objects.count() == 0


@pytest.mark.parametrize(
    "error",
    [
        openai.RateLimitError("slow down", response=httpx2.Response(429, request=REQUEST), body=None),
        openai.InternalServerError("oops", response=httpx2.Response(500, request=REQUEST), body=None),
        openai.APITimeoutError(request=REQUEST),
    ],
)
def test_service_problems_say_unavailable(fake_openai, db, error):
    fake_openai.answer = error
    with pytest.raises(AssistantError, match=UNAVAILABLE):
        ask(UserFactory(), "hello")


def test_empty_or_cut_off_answer_is_unavailable(fake_openai, db):
    fake_openai.answer = reply(text="", status="incomplete")
    with pytest.raises(AssistantError, match=UNAVAILABLE):
        ask(UserFactory(), "hello")
