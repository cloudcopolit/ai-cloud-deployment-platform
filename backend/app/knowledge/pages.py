"""The guide as pages and sections. A heading that starts with error codes explains them.

The English text is the guide: search and the assistant read it. A page can also stand in Arabic
(guide/ar), with the same sections in the same order and the same anchors."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from typing import Literal

Language = Literal["en", "ar"]
FOLDER = Path(__file__).with_name("guide")
ARABIC = FOLDER / "ar"
ORDER = (
    "start",
    "analysis",
    "design",
    "aws",
    "servers",
    "environments",
    "variables",
    "deploying",
    "delivery",
    "watching",
    "alerts",
    "assistant",
    "apps",
    "billing",
    "domains",
    "team",
    "cli",
    "problems",
)
_CODES = re.compile(r"^((?:[A-Z][A-Z0-9_]+(?:, )?)+): (.+)$")


@dataclass(frozen=True)
class Section:
    anchor: str
    heading: str
    text: str  # Markdown, without the heading
    codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Page:
    slug: str
    title: str
    summary: str
    sections: tuple[Section, ...]
    language: Language = "en"
    # an Arabic page: the English text it says the same as
    of: str | None = None


def anchor_of(heading: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")


def _section(raw: str) -> Section:
    heading, _, text = raw.partition("\n")
    codes: tuple[str, ...] = ()
    if found := _CODES.match(heading):
        codes = tuple(found[1].split(", "))
        said = found[2]
        heading = said[0].upper() + said[1:]
    return Section(anchor_of(heading), heading, text.strip(), codes)


def parse(slug: str, raw: str) -> Page:
    """A file is a title and a summary between two lines of dashes, then sections with ##."""
    _, head, body = raw.split("---\n", 2)
    fields = dict(line.split(": ", 1) for line in head.strip().splitlines())
    sections = tuple(_section(part) for part in body.split("\n## ")[1:])
    return Page(slug, fields["title"], fields["summary"], sections, of=fields.get("of"))


@lru_cache
def guide() -> tuple[Page, ...]:
    return tuple(parse(slug, (FOLDER / f"{slug}.md").read_text(encoding="utf-8")) for slug in ORDER)


def fingerprint(slug: str) -> str:
    """Of the English text. An Arabic page names the one it was written after."""
    return sha256((FOLDER / f"{slug}.md").read_bytes()).hexdigest()[:12]


def _in_arabic(page: Page) -> Page:
    file = ARABIC / f"{page.slug}.md"
    if not file.exists():
        return page
    said = parse(page.slug, file.read_text(encoding="utf-8"))
    sections = tuple(
        replace(arabic, anchor=english.anchor, codes=english.codes)
        for arabic, english in zip(said.sections, page.sections, strict=True)
    )
    return replace(said, sections=sections, language="ar")


@lru_cache
def guide_in(language: Language) -> tuple[Page, ...]:
    """What nobody translated yet comes in English, and says so."""
    return tuple(_in_arabic(page) for page in guide()) if language == "ar" else guide()
