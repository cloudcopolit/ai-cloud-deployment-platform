"""The Arabic pages of the guide say what the English ones say, and the Arabic pages of the site
know the texts this API writes."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.switches import MEANINGS
from app.knowledge.pages import ARABIC, fingerprint, guide, guide_in, parse
from app.modules.billing.public import _TOGETHER
from app.modules.status.service import PARTS

PAGES = sorted(file.stem for file in ARABIC.glob("*.md"))
WEB = Path(__file__).resolve().parents[2] / "frontend/src/lib"


@pytest.mark.parametrize("slug", PAGES)
def test_an_arabic_page_says_the_same_as_the_english_one(slug: str) -> None:
    english = next(page for page in guide() if page.slug == slug)
    arabic = parse(slug, (ARABIC / f"{slug}.md").read_text(encoding="utf-8"))
    assert arabic.of == fingerprint(slug), (
        "The English page changed. Bring the Arabic one in line, then run "
        "scripts/dev/guide-in-arabic.sh."
    )
    assert len(arabic.sections) == len(english.sections)
    for ours, theirs in zip(arabic.sections, english.sections, strict=True):
        for what in (r"`([^`]+)`", r"\]\(([^)]+)\)"):  # code, and where links lead
            there = sorted(re.findall(what, theirs.text))
            assert sorted(re.findall(what, ours.text)) == there, ours.heading
        # names on buttons stay as the product writes them
        named = {name for name in re.findall(r"\*\*([^*]+)\*\*", ours.text) if name.isascii()}
        assert named <= set(re.findall(r"\*\*([^*]+)\*\*", theirs.text)), ours.heading


def test_the_guide_in_arabic_keeps_its_anchors_and_says_what_is_english(client: TestClient) -> None:
    listed = {page["slug"]: page for page in client.get("/guide?language=ar").json()}
    assert {slug for slug, page in listed.items() if page["language"] == "ar"} == set(PAGES)
    assert listed["start"]["title"] == "البداية"
    page = client.get("/guide/start?language=ar").json()
    plain = client.get("/guide/start").json()
    assert (page["language"], plain["language"]) == ("ar", "en")
    assert [s["anchor"] for s in page["sections"]] == [s["anchor"] for s in plain["sections"]]
    assert client.get("/guide/problems?language=ar").json()["language"] == "en"
    assert client.get("/guide?language=fr").status_code == 422
    assert guide_in("en") == guide()


@pytest.mark.skipif(not WEB.exists(), reason="this image holds the backend alone")
def test_the_site_knows_the_pages_and_the_texts_of_this_api() -> None:
    guide_file = (WEB / "guide.ts").read_text(encoding="utf-8")
    [listed] = re.findall(r"GUIDE_IN_ARABIC[^\[]*\[([^\]]*)\]", guide_file)
    assert sorted(re.findall(r"'([\w-]+)'", listed)) == PAGES
    known = (WEB / "text/arabic/from-the-api.ts").read_text(encoding="utf-8")
    prices = (WEB / "text/arabic/prices.ts").read_text(encoding="utf-8")
    written = [
        *_TOGETHER.values(),
        *(name for _, name, _, _ in PARTS),
        *(meaning.message for meaning in MEANINGS.values() if meaning.message),
    ]
    missing = [
        text for text in written if not re.search(rf"'?{re.escape(text)}'?:", known + prices)
    ]
    assert missing == []
