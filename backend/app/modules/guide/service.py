"""The guide for customers: its pages for everybody, and search for people who are signed in."""

from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.knowledge.pages import Page, guide
from app.knowledge.store import search
from app.modules.guide.schemas import PageLink, PageRead, PassageRead, SectionRead


def list_pages() -> list[PageLink]:
    return [PageLink(slug=p.slug, title=p.title, summary=p.summary) for p in guide()]


def _page(slug: str) -> Page:
    found = next((page for page in guide() if page.slug == slug), None)
    if found is None:
        raise NotFound("The guide has no such page.")
    return found


def read_page(slug: str) -> PageRead:
    page = _page(slug)
    sections = [
        SectionRead(anchor=s.anchor, heading=s.heading, text=s.text, codes=list(s.codes))
        for s in page.sections
    ]
    return PageRead(slug=page.slug, title=page.title, summary=page.summary, sections=sections)


def find(db: Session, question: str) -> list[PassageRead]:
    return [
        PassageRead(
            page=found.passage.source.removeprefix("guide/"),
            anchor=found.passage.anchor,
            title=found.passage.title,
            heading=found.passage.heading,
            text=found.passage.text,
            by_words=found.by_words,
            by_meaning=found.by_meaning,
        )
        for found in search(db, question)
    ]
