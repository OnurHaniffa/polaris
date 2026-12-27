import httpx
import pytest
from django.core.exceptions import ValidationError

from apps.ingestion.obs import fetch_obs_page, html_to_text, validate_obs_url


@pytest.mark.parametrize(
    "url",
    [
        "http://obs.acibadem.edu.tr/oibs/x",
        "https://obs.acibadem.edu.tr.evil.com/oibs/x",
        "https://evil.com/?obs.acibadem.edu.tr",
        "https://user:pw@obs.acibadem.edu.tr/oibs/x",
        "https://obs.acibadem.edu.tr:8443/oibs/x",
    ],
)
def test_rejects_unsafe_obs_urls(url):
    with pytest.raises(ValidationError):
        validate_obs_url(url)


def test_accepts_exact_obs_host():
    url = "https://obs.acibadem.edu.tr/oibs/bologna/progCourseDetails.aspx?lang=en"
    assert validate_obs_url(url) == url


def test_html_to_text_keeps_table_rows():
    html = "<table><tr><th>LO</th><th>Text</th></tr><tr><td>1</td><td>Design &amp; test</td></tr></table><script>x()</script>"
    assert html_to_text(html) == "LO | Text\n1 | Design & test"


def test_fetch_refuses_redirect(monkeypatch):
    real_client = httpx.Client
    transport = httpx.MockTransport(lambda request: httpx.Response(302, headers={"Location": "http://169.254.169.254/"}))
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: real_client(transport=transport, **kwargs))
    with pytest.raises(ValidationError):
        fetch_obs_page("https://obs.acibadem.edu.tr/oibs/x")
