"""The app frame every page shares: sidebar, app bar, Ask POlaris button, fonts and icons (redesign Task 1)."""

import re
from types import SimpleNamespace

import pytest
from django.urls import reverse

from apps.assistant import services
from apps.core.navigation import nav_items_for
from apps.core.tests.factories import MembershipFactory, ProgramFactory, UserFactory

pytestmark = pytest.mark.django_db


def login(client, *roles):
    user, program = UserFactory(), ProgramFactory()
    for role in roles:
        MembershipFactory(user=user, program=program, role=role)
    client.force_login(user)
    return user


def link_to(html, url):
    match = re.search(rf'<a[^>]*href="{re.escape(url)}"[^>]*>.*?</a>', html, re.S)
    assert match, f"no link to {url}"
    return match.group(0)


def test_sidebar_marks_active_item_with_icon(client):
    login(client, "head")
    html = client.get(reverse("reports:department")).content.decode()
    assert 'class="pl-sidebar' in html
    link = link_to(html, reverse("reports:department"))
    assert 'aria-current="page"' in link
    assert "bi-" in link


def test_ask_button_is_in_the_app_bar(client):
    login(client, "instructor")
    html = client.get(reverse("catalog:teaching")).content.decode()
    appbar = re.search(r'<header class="pl-appbar.*?</header>', html, re.S)
    assert appbar and "Ask POlaris" in appbar.group(0)
    assert "pl-ask-launch" not in html


def test_ask_partial_has_no_frame(client, monkeypatch):
    login(client, "instructor")
    reply = SimpleNamespace(
        output_text="Hi.", status="completed", model="gpt-5.4-mini", usage=SimpleNamespace(input_tokens=1, output_tokens=1)
    )
    monkeypatch.setattr(services, "_client", lambda: SimpleNamespace(responses=SimpleNamespace(create=lambda **kw: reply)))
    html = client.post(reverse("assistant:ask"), {"question": "hello"}).content.decode()
    assert "pl-sidebar" not in html and "Hi." in html


def test_login_page_has_no_sidebar(client):
    response = client.get(reverse("accounts:login"))
    assert response.status_code == 200
    assert "pl-sidebar" not in response.content.decode()


def test_role_switch_form_in_sidebar(client):
    login(client, "head", "instructor")
    html = client.get(reverse("catalog:teaching")).content.decode()
    sidebar = re.search(r'<aside class="pl-sidebar.*?</aside>', html, re.S).group(0)
    assert "View as" in sidebar
    assert re.search(rf'<form method="post" action="{re.escape(reverse("accounts:switch_role"))}"', sidebar)


def test_fonts_and_icons_are_pinned(client):
    login(client, "instructor")
    html = client.get(reverse("catalog:teaching")).content.decode()
    assert "family=Geist:wght@400;500;600;700" in html
    assert "bootstrap-icons@1.11.3" in html


def test_nav_items_have_icons():
    items = nav_items_for("head", "/department/")
    assert items and all(item["icon"] for item in items)


def test_setup_page_head_is_first_element_in_main(client):
    from apps.core.tests.factories import CourseFactory, OfferingFactory

    user, program = UserFactory(), ProgramFactory()
    MembershipFactory(user=user, program=program, role="instructor")
    offering = OfferingFactory(course=CourseFactory(program=program), instructors=[user])
    client.force_login(user)
    html = client.get(reverse("outcomes:setup", kwargs={"offering_id": offering.pk})).content.decode()
    assert re.search(r"<main\b[^>]*>\s*<[^>]*\bpl-pagehead\b", html), "page head must be the first element in <main>"
