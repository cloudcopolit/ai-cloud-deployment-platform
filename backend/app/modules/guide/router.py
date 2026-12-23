from typing import Annotated

from fastapi import APIRouter, Query

from app.core.dependencies import DbSession
from app.knowledge.pages import Language
from app.modules.auth.dependencies import CurrentUser
from app.modules.guide import service
from app.modules.guide.schemas import PageLink, PageRead, PassageRead

router = APIRouter(tags=["guide"])


@router.get("/guide")
def list_pages(language: Language = "en") -> list[PageLink]:
    return service.list_pages(language)


@router.get("/guide/{slug}")
def read_page(slug: str, language: Language = "en") -> PageRead:
    return service.read_page(slug, language)


@router.get("/knowledge/search")
def search_knowledge(
    db: DbSession, user: CurrentUser, q: Annotated[str, Query(min_length=2, max_length=500)]
) -> list[PassageRead]:
    """Passages of the guide that answer a question. No model writes anything here."""
    return service.find(db, q)
