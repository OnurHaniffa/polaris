from django.template import Context, Template
from django.test import RequestFactory


def render(qs, tag):
    request = RequestFactory().get("/department/?" + qs)
    return Template("{% load polaris %}" + tag).render(Context({"request": request}))


def test_changes_one_key_and_keeps_the_rest():
    assert render("f=1&cohort=2023&page=3", "{% query_transform page=4 %}") == "?f=1&amp;cohort=2023&amp;page=4"


def test_empty_value_removes_key():
    assert render("f=1&closed_only=1", "{% query_transform closed_only='' %}") == "?f=1"


def test_never_returns_empty_string():
    assert render("page=2", "{% query_transform page=None %}") == "?"
