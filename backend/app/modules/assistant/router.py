from uuid import UUID

from fastapi import APIRouter, Request, status

from app.core.dependencies import DbSession
from app.modules.assistant import service
from app.modules.assistant.schemas import AskRequest, QuestionRead, SuggestionUsed
from app.modules.auth.dependencies import CurrentUser

router = APIRouter(prefix="/assistant/questions", tags=["assistant"])


@router.post("", response_model=QuestionRead, status_code=status.HTTP_202_ACCEPTED)
def ask(data: AskRequest, db: DbSession, user: CurrentUser, request: Request) -> QuestionRead:
    return service.ask(db, user, data, request)


@router.get("/{question_id}/thread", response_model=list[QuestionRead])
def read_thread(question_id: UUID, db: DbSession, user: CurrentUser) -> list[QuestionRead]:
    """This question and the ones it belongs to, oldest first."""
    return service.thread(db, user, question_id)


@router.get("/{question_id}", response_model=QuestionRead)
def read(question_id: UUID, db: DbSession, user: CurrentUser) -> QuestionRead:
    """Ask every second or two until the status is DONE or FAILED. When it is LOOKING, call
    ``go-on``."""
    return service.read(db, user, service.mine(db, user, question_id))


@router.post("/{question_id}/go-on", response_model=QuestionRead)
def go_on(question_id: UUID, db: DbSession, user: CurrentUser, request: Request) -> QuestionRead:
    """Look at what the assistant asks for, with the rights of the person who asked. Only their
    page calls this, so nothing is looked at when nobody waits."""
    return service.go_on(db, user, question_id, request)


@router.post(
    "/{question_id}/plan", response_model=SuggestionUsed, status_code=status.HTTP_201_CREATED
)
def use_suggestion(
    question_id: UUID, db: DbSession, user: CurrentUser, request: Request
) -> SuggestionUsed:
    """Make a plan from what the assistant suggests. It waits for approval like every other."""
    return service.use_suggestion(db, user, question_id, request)


@router.delete("/{question_id}/thread", status_code=status.HTTP_204_NO_CONTENT)
def forget_thread(question_id: UUID, db: DbSession, user: CurrentUser) -> None:
    service.forget(db, user, question_id)
