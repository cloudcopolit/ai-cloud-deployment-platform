"""Would a person see anything? An application can answer every health check and still show an empty
page: its scripts are asked for over ``http://``, or are not there. This looks at the first page the
way a browser does, asks for its own scripts and styles, and says what a browser would not accept.
Nothing of the page is run, and no other host is asked."""

from __future__ import annotations

from collections.abc import Iterator
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

MOST_FILES = 8
MOST_BYTES = 500_000
MOST_TURNS = 6


class _Files(HTMLParser):
    """Scripts and styles in the order of the page."""

    def __init__(self) -> None:
        super().__init__()
        self.base = ""
        self.found: list[tuple[str, str]] = []  # kind, address as it is written

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        said = {name: value or "" for name, value in attrs}
        if tag == "base" and said.get("href") and not self.base:
            self.base = said["href"]
        elif tag == "script" and said.get("src"):
            self.found.append(("script", said["src"]))
        elif tag == "link" and "stylesheet" in said.get("rel", "").lower() and said.get("href"):
            self.found.append(("style", said["href"]))


def _read(http: httpx.Client, url: str) -> tuple[httpx.Response, str]:
    body = b""
    with http.stream("GET", url, headers={"Accept": "text/html,*/*;q=0.8"}) as response:
        for part in response.iter_bytes():
            body += part
            if len(body) >= MOST_BYTES:
                break
    return response, body[:MOST_BYTES].decode(response.encoding or "utf-8", "replace")


def _wrong(http: httpx.Client, kind: str, url: str) -> str | None:
    """What is wrong with one file, or None. The first bytes are enough."""
    with http.stream("GET", url) as response:
        told = response.headers.get("content-type", "").split(";")[0].strip().lower()
        if response.status_code >= 400:
            return f"answers {response.status_code}"
        # a page for everything that is not there: a browser runs no script that says it is HTML
        if response.status_code == 200 and told == "text/html":
            return f"is a page and no {kind}"
    return None


def _look(http: httpx.Client, url: str) -> Iterator[str]:
    host, seen = urlsplit(url).netloc, set[str]()
    for _ in range(MOST_TURNS):
        response, text = _read(http, url)
        if not response.has_redirect_location:
            break
        seen.add(url)
        target = urlsplit(urljoin(url, response.headers["location"]))
        if target.netloc != host:
            return  # a page of somebody else, such as a sign-in
        # visitors are brought back to https on the way, and ask again
        url = target._replace(scheme=urlsplit(url).scheme, fragment="").geturl()
        if url in seen:
            yield "The first page sends its visitors in a circle, so no browser shows it."
            return
    if response.status_code != 200 or "html" not in response.headers.get("content-type", ""):
        return
    page = _Files()
    page.feed(text)
    base = urljoin(url, page.base)
    files = list(dict.fromkeys((kind, urljoin(base, address)) for kind, address in page.found))
    plain = [one for _, one in files if one.startswith("http://")] if base[:5] == "https" else []
    if plain:
        yield (
            f"The first page asks for {len(plain)} of its {len(files)} scripts and styles over "
            "http://. Browsers refuse that on an https:// page, so it stays empty or without its "
            "looks. The application does not know that its visitors use HTTPS."
        )
        return
    wrong = []
    for kind, one in [(k, f) for k, f in files if urlsplit(f).netloc == host][:MOST_FILES]:
        if why := _wrong(http, kind, one):
            wrong.append(f"{urlsplit(one).path[:120]} {why}")
    if wrong:
        more = f", and {len(wrong) - 1} more" if len(wrong) > 1 else ""
        yield f"The first page asks for files that a browser cannot use: {wrong[0]}{more}."


def look(url: str, *, transport: httpx.BaseTransport | None = None) -> str | None:
    """One sentence for people, or None when there is nothing to say. Never an error: the
    application answered, and this is only advice."""
    try:
        with httpx.Client(timeout=10, follow_redirects=False, transport=transport) as http:
            return next(_look(http, url), None)
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, LookupError):
        return None
