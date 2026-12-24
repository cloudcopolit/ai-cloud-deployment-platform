"""What a browser would refuse although every health check is green."""

from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.deploy import page
from tests.deploy_world import World, build_world
from tests.fakes import FakeGitHub

HOME = "https://app.x/"
Answer = tuple[int, dict[str, str], str]
HTML = {"content-type": "text/html; charset=utf-8"}


def site(**files: Answer) -> tuple[httpx.MockTransport, list[str]]:
    """Paths with ``_`` for ``/``, so that a site is one line; ``home`` is the first page."""
    asked: list[str] = []
    places = {("/" if n == "home" else "/" + n.replace("_", "/")): a for n, a in files.items()}

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        status, headers, text = places.get(request.url.path, (404, HTML, "not here"))
        return httpx.Response(status, headers=headers, text=text)

    return httpx.MockTransport(handler), asked


def home(body: str) -> Answer:
    return 200, HTML, f"<!doctype html><html><head>{body}</head><body></body></html>"


SCRIPT: Answer = (200, {"content-type": "text/javascript"}, "1")
STYLE: Answer = (200, {"content-type": "text/css"}, "a{}")


def test_a_page_whose_files_are_there_needs_no_word() -> None:
    transport, asked = site(
        home=home(
            '<base href="/build/"><script src="app.js"></script><script>inline()</script>'
            '<link rel=stylesheet href="/a"><script src="https://cdn.example/x.js"></script>'
        ),
        a=STYLE,
        **{"build_app.js": SCRIPT},
    )
    assert page.look(HOME, transport=transport) is None
    assert asked == [HOME, "https://app.x/build/app.js", "https://app.x/a"]  # and nobody else


def test_files_over_plain_http_leave_the_page_empty() -> None:
    """koel on AWS: green, and blank."""
    links = '<link rel="stylesheet" href="http://app.x/a.css"><script src="http://app.x/a.js">'
    transport, asked = site(home=home(links + '</script><script src="/b.js"></script>'))
    said = page.look(HOME, transport=transport)
    assert said is not None
    assert "2 of its 3 scripts and styles over http://" in said
    assert asked == [HOME]
    plain = "http://10.0.0.7/"  # a server without a domain: everything is http, and works
    assert page.look(plain, transport=site(home=home(links))[0]) is None


@pytest.mark.parametrize(
    ("answer", "said"),
    [((404, HTML, ""), "/a.js answers 404"), (home(""), "/a.js is a page and no script")],
)
def test_a_file_that_is_not_there(answer: Answer, said: str) -> None:
    transport, _ = site(
        home=home('<script src="/a.js"></script><script src="/b.js"></script>'), **{"a.js": answer}
    )
    assert f"{said}, and 1 more." in str(page.look(HOME, transport=transport))


def test_a_page_that_sends_everybody_to_itself() -> None:
    """Rails with ``force_ssl`` and nobody who says that the visitor uses HTTPS."""
    transport, _ = site(home=(301, {"location": "http://app.x/"}, ""))
    assert "in a circle" in str(page.look(HOME, transport=transport))
    transport, asked = site(home=(302, {"location": "/in"}, ""), **{"in": home("")})
    assert page.look(HOME, transport=transport) is None
    assert asked == [HOME, "https://app.x/in"]
    elsewhere = site(home=(302, {"location": "https://login.example/"}, ""))
    assert page.look(HOME, transport=elsewhere[0]) is None
    assert elsewhere[1] == [HOME]


def refused(_: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("no")


@pytest.mark.parametrize(
    "answer",
    [
        lambda _: httpx.Response(200, json={"status": "ok"}),
        lambda _: httpx.Response(404),
        lambda _: httpx.Response(200, headers={"content-type": "text/html; charset=no-such"}),
        refused,
    ],
)
def test_nothing_to_say_is_no_error(answer: Callable[[httpx.Request], httpx.Response]) -> None:
    assert page.look(HOME, transport=httpx.MockTransport(answer)) is None


@pytest.fixture
def world(
    client: TestClient,
    db_session: Session,
    fake_github: FakeGitHub,
    monkeypatch: pytest.MonkeyPatch,
) -> World:
    return build_world(client, db_session, fake_github, monkeypatch)


def test_the_release_works_and_says_what_a_browser_would_refuse(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(page, "look", lambda url, **_: f"{url} is empty.")
    done = world.release()
    assert done["status"] == "SUCCESS"
    [shown] = [step for step in done["steps"] if step["step_type"] == "HEALTH_CHECK"]
    assert shown["status"] == "SUCCESS"
    assert shown["output_data"]["note"].endswith(" is empty.")
