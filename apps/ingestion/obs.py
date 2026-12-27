"""Safe fetch and text extraction for public OBS Bologna course pages."""

from html.parser import HTMLParser
from urllib.parse import urlsplit

import httpx
from django.core.exceptions import ValidationError

OBS_HOST = "obs.acibadem.edu.tr"
MAX_BYTES = 2 * 1024 * 1024
TIMEOUT = httpx.Timeout(20.0)


def validate_obs_url(url: str) -> str:
    parts = urlsplit((url or "").strip())
    try:
        port = parts.port
    except ValueError:  # "…:99999" or "…:abc": urlsplit only complains when the port is read
        port = -1
    if parts.scheme != "https" or parts.hostname != OBS_HOST or port not in (None, 443):
        raise ValidationError(f"Paste a link that starts with https://{OBS_HOST}/")
    if parts.username or parts.password:
        raise ValidationError("That link contains a username or password.")
    return parts.geturl()


def fetch_obs_page(url: str) -> str:
    url = validate_obs_url(url)
    with (
        httpx.Client(timeout=TIMEOUT, follow_redirects=False, headers={"User-Agent": "POlaris course import"}) as client,
        client.stream("GET", url) as response,
    ):
        if response.is_redirect:
            raise ValidationError("OBS redirected the request. Open the final page and copy that address.")
        response.raise_for_status()
        chunks = []
        size = 0
        for chunk in response.iter_bytes():
            size += len(chunk)
            if size > MAX_BYTES:
                raise ValidationError("That page is unexpectedly large. Upload the syllabus file instead.")
            chunks.append(chunk)
        encoding = response.encoding or "utf-8"
    return b"".join(chunks).decode(encoding, errors="replace")


class _TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "head"}
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "table", "section"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip_depth += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")
        elif tag in {"td", "th"}:
            self.parts.append(" | ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip_depth:
            self.skip_depth -= 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip_depth and data.strip():
            self.parts.append(" ".join(data.split()))


def html_to_text(html: str) -> str:
    parser = _TextExtractor()
    parser.feed(html)
    lines = [" ".join(line.split()).strip(" |") for line in "".join(parser.parts).splitlines()]
    return "\n".join(line for line in lines if line)
