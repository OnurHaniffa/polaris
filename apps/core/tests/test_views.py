import pytest

pytestmark = pytest.mark.django_db

PASSWORD = "a-long-test-password"


@pytest.fixture
def user(django_user_model):
    return django_user_model.objects.create_user("elif@live.acibadem.edu.tr", PASSWORD, first_name="Elif", last_name="Yıldız")


def test_healthz(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"db": "ok", "cache": "ok"}


def test_healthz_reports_a_dead_cache(client, monkeypatch):
    def broken(*args, **kwargs):
        raise ConnectionError("redis is down")

    monkeypatch.setattr("apps.core.views.cache.set", broken)
    response = client.get("/healthz")
    assert response.status_code == 503
    assert response.json()["cache"] == "down"


def test_healthz_does_not_expose_dependency_errors(client, monkeypatch):
    def broken():
        raise ConnectionError("postgres://private-connection")

    monkeypatch.setattr("apps.core.views.connection.ensure_connection", broken)
    response = client.get("/healthz")

    assert response.status_code == 503
    assert response.json() == {"db": "down", "cache": "ok"}
    assert b"private-connection" not in response.content


def test_home_requires_login(client):
    response = client.get("/")
    assert response.status_code == 302
    assert response["Location"] == "/login/?next=/"


def test_login_with_email_then_home(client, user):
    assert client.get("/login/").status_code == 200
    response = client.post("/login/", {"username": user.email, "password": PASSWORD})
    assert response.status_code == 302
    assert response["Location"] == "/"
    home = client.get("/")
    assert b"Welcome to POlaris" in home.content  # no role yet → welcome page
    assert b"X-CSRFToken" in home.content  # HTMX gets the CSRF token from <body>


def test_wrong_password_is_rejected(client, user):
    response = client.post("/login/", {"username": user.email, "password": "nope"})
    assert response.status_code == 200
    assert not response.wsgi_request.user.is_authenticated


def test_403_page_uses_the_layout_and_shows_the_reason(rf):
    from django.contrib.auth.models import AnonymousUser
    from django.template.loader import render_to_string

    request = rf.get("/")
    request.user = AnonymousUser()
    html = render_to_string("403.html", {"exception": "Fall 2025 is closed."}, request=request)
    assert "Fall 2025 is closed." in html
    assert "<title>Can't change this · POlaris</title>" in html
    assert "polaris.css" in html  # rendered inside base.html


def test_sentry_check_hidden_from_normal_user(client, user):
    client.force_login(user)
    assert client.get("/ops/sentry-check/").status_code == 404


def test_sentry_check_raises_for_superuser(client, django_user_model):
    superuser = django_user_model.objects.create_superuser("admin@example.com", "password")
    client.force_login(superuser)
    client.raise_request_exception = False
    assert client.get("/ops/sentry-check/").status_code == 500
