from typing import Annotated

from fastapi import APIRouter, Query

from app.core.dependencies import DbSession
from app.modules.auth.dependencies import CurrentUser
from app.modules.guide import service
from app.modules.guide.schemas import PageLink, PageRead, PassageRead

router = APIRouter(tags=["guide"])


@router.get("/guide")
def list_pages() -> list[PageLink]:
    return service.list_pages()


@router.get("/guide/{slug}")
def read_page(slug: str) -> PageRead:
    return service.read_page(slug)


@router.get("/knowledge/search")
def search_knowledge(
    db: DbSession, user: CurrentUser, q: Annotated[str, Query(min_length=2, max_length=500)]
) -> list[PassageRead]:
    """Passages of the guide that answer a question. No model writes anything here."""
    return service.find(db, q)
