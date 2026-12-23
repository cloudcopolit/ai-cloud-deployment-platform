"""The guide as pages and sections. A heading that starts with error codes explains them."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

FOLDER = Path(__file__).with_name("guide")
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
    return Page(slug, fields["title"], fields["summary"], sections)


@lru_cache
def guide() -> tuple[Page, ...]:
    return tuple(parse(slug, (FOLDER / f"{slug}.md").read_text(encoding="utf-8")) for slug in ORDER)
