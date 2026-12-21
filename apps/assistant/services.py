"""Ask POlaris: one OpenAI call per question, answered inside the web request.

Reasoning effort is "low" and the client gives up after 25 s, so an answer comes back well inside
gunicorn's 30 s timeout. No SDK retries for the same reason: the user can simply ask again."""

import logging
from datetime import timedelta
from functools import cache

import openai
from django.conf import settings
from django.utils import timezone

from apps.ingestion.extraction import cost_usd

from .context import offering_context, program_context
from .guide import GUIDE, SYSTEM_PROMPT
from .models import AssistantMessage

logger = logging.getLogger(__name__)

DAILY_QUESTION_LIMIT = 30  # about $0.003 each on gpt-5.4-mini, so at most ~10 cents per user per day
HISTORY_EXCHANGES = 3  # earlier question/answer pairs sent back, so follow-ups make sense
HISTORY_WINDOW = timedelta(hours=2)  # older exchanges start a fresh conversation
MAX_QUESTION_CHARS = 1000
MAX_OUTPUT_TOKENS = 4000  # reasoning tokens count toward this

NOT_CONFIGURED = "Ask POlaris isn't configured on this server yet."
UNAVAILABLE = "Ask POlaris is unavailable right now. Please try again in a minute."
CONFIG_ERRORS = (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError)


class AssistantError(Exception):
    """A message to show the user instead of an answer."""


@cache
def _client() -> openai.OpenAI:
    # Built on first use, so tests and servers without a key never need one at import time.
    return openai.OpenAI(timeout=25.0, max_retries=0)


def _instructions(offering, program) -> str:
    if offering is not None:
        data = offering_context(offering)
    elif program is not None:
        data = program_context(program)
    else:
        data = "No page data: answer from the guide."
    return f"{SYSTEM_PROMPT}\n\n{GUIDE}\n\nDATA FOR THIS PAGE\n\n{data}"


def _history(user, offering) -> list[dict]:
    recent = AssistantMessage.objects.filter(
        user=user, offering=offering, created_at__gte=timezone.now() - HISTORY_WINDOW
    ).order_by("-created_at", "-id")[:HISTORY_EXCHANGES]
    messages = []
    for m in reversed(recent):
        messages += [{"role": "user", "content": m.question}, {"role": "assistant", "content": m.answer}]
    return messages


def ask(user, question: str, *, offering=None, program=None) -> AssistantMessage:
    """Answer `question` for `user`, with the data of an offering or a program page. Raises AssistantError
    with a message for the user when the question is refused or the model can't be reached."""
    question = question.strip()
    if not question:
        raise AssistantError("Type a question first.")
    if len(question) > MAX_QUESTION_CHARS:
        raise AssistantError(f"Please keep the question under {MAX_QUESTION_CHARS} characters.")
    since = timezone.now() - timedelta(days=1)
    if AssistantMessage.objects.filter(user=user, created_at__gte=since).count() >= DAILY_QUESTION_LIMIT:
        raise AssistantError(f"You've asked {DAILY_QUESTION_LIMIT} questions in the last 24 hours. Please try again tomorrow.")

    try:
        response = _client().responses.create(
            model=settings.OPENAI_MODEL,
            instructions=_instructions(offering, program),
            input=[*_history(user, offering), {"role": "user", "content": question}],
            reasoning={"effort": "low"},
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
    except CONFIG_ERRORS as exc:
        logger.warning("Ask POlaris misconfigured: %s", type(exc).__name__)
        raise AssistantError(NOT_CONFIGURED) from exc
    except openai.APIError as exc:  # rate limits, server errors, timeouts, rejected requests
        logger.warning("Ask POlaris call failed: %s", type(exc).__name__)
        raise AssistantError(UNAVAILABLE) from exc
    except openai.OpenAIError as exc:  # not an API error: the client could not be built (no key)
        logger.warning("Ask POlaris has no API key")
        raise AssistantError(NOT_CONFIGURED) from exc

    answer = (response.output_text or "").strip()
    if not answer:  # e.g. the whole budget went on reasoning
        raise AssistantError(UNAVAILABLE)
    usage = response.usage
    return AssistantMessage.objects.create(
        user=user,
        offering=offering,
        question=question,
        answer=answer,
        model=response.model or "",
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cost_usd=cost_usd(response.model or "", usage.input_tokens, usage.output_tokens),
    )
