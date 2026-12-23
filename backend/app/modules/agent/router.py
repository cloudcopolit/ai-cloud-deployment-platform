from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import FileResponse, PlainTextResponse
from starlette.background import BackgroundTask

from app.core.dependencies import DbSession
from app.integrations.github_app import GitHubClient, get_github_client
from app.modules.agent import service
from app.modules.agent.dependencies import CurrentServer
from app.modules.agent.install import install_script, published
from app.modules.agent.schemas import (
    Answer,
    Asked,
    Greeting,
    Joined,
    JoinRequest,
    Next,
    Outcome,
    Program,
    Report,
)
from app.servers import progress

router = APIRouter(prefix="/agent", tags=["agent"])


@router.get("/install.sh", response_class=PlainTextResponse)
def get_install_script() -> str:
    """Installs the agent; the one-time key is its argument."""
    return install_script()


@router.post("/v1/join", response_model=Joined)
def join(data: JoinRequest, db: DbSession, request: Request) -> Joined:
    return service.join(db, data, request)


@router.get("/v1/program", response_model=Program)
def get_program(server: CurrentServer) -> Program:
    """For `cloudpilot-agent update`, which a person starts on the server."""
    return published()


@router.post("/v1/work", response_model=Next)
def ask_for_work(data: Greeting, db: DbSession, server: CurrentServer) -> Next:
    """Says that the server is there, and answers with an order or with when to ask again."""
    return service.next_work(db, server, data)


@router.get("/v1/work/{work_id}/source", response_class=FileResponse)
def get_source(
    work_id: UUID,
    db: DbSession,
    server: CurrentServer,
    github: Annotated[GitHubClient, Depends(get_github_client)],
) -> FileResponse:
    path, folder = service.source_of(db, server, work_id, github)
    return FileResponse(
        path, media_type="application/gzip", background=BackgroundTask(folder.cleanup)
    )


@router.post("/v1/work/{work_id}/report", response_model=Asked)
def report_steps(work_id: UUID, data: Report, db: DbSession, server: CurrentServer) -> Asked:
    """Also without steps, every few seconds: the agent is still at it. While it works it does
    not ask for work, so questions reach it here."""
    progress.report(db, server, work_id, data.steps)
    return Asked(questions=service.questions_for(db, server))


@router.post("/v1/questions/{question_id}/answer", status_code=status.HTTP_204_NO_CONTENT)
def answer_question(question_id: UUID, data: Answer, db: DbSession, server: CurrentServer) -> None:
    service.take_answer(db, server, question_id, data)


@router.post("/v1/work/{work_id}/outcome", status_code=status.HTTP_204_NO_CONTENT)
def finish_work(work_id: UUID, data: Outcome, db: DbSession, server: CurrentServer) -> None:
    progress.finish(db, server, work_id, data)
