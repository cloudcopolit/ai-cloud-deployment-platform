from pydantic import BaseModel

from app.knowledge.pages import Language


class SectionRead(BaseModel):
    anchor: str
    heading: str
    text: str
    # error codes this section explains
    codes: list[str]


class PageLink(BaseModel):
    slug: str
    title: str
    summary: str
    # the language of this text; English where nobody translated it yet
    language: Language


class PageRead(PageLink):
    sections: list[SectionRead]


class PassageRead(BaseModel):
    """A passage that answers a question, and where it stands in the guide."""

    page: str
    anchor: str
    title: str
    heading: str
    text: str
    # how it was found: by the words of the question, by its meaning, or both
    by_words: bool
    by_meaning: bool
