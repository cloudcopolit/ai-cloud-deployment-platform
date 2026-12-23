"""Questions to the assistant. The work goes back and forth between two processes, because neither
may do both parts (ADR-067): a worker talks to the language model and has no way to a customer's
AWS; the API can look at things, and does so only in a request of the person who asked. While
their page waits it calls ``go_on``; when they close it, nothing is looked at any more."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from cloudpilot_ai.assistant import Answer, Look
from cloudpilot_ai.assistant.contracts import LookKind
from fastapi import Request
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import settings
from app.core.errors import CloudPilotError, Conflict, NotFound, RateLimited
from app.core.permissions import access_to, require
from app.core.ratelimit import hit
from app.knowledge.pages import guide
from app.models import (
    AssistantNote,
    AssistantQuestion,
    Deployment,
    Environment,
    Project,
    Team,
    User,
)
from app.modules.assistant import looks, suggestion
from app.modules.assistant.looks import Found, Subject
from app.modules.assistant.schemas import (
    AnswerPage,
    AnswerRead,
    AskRequest,
    QuestionRead,
    StepRead,
    SuggestionRead,
    SuggestionUsed,
)
from app.modules.deployments.queries import deployment_for
from app.modules.environments.lookup import environment_for
from app.modules.observe import service as observe

logger = logging.getLogger("cloudpilot.assistant")
OPEN = ("QUEUED", "THINKING", "LOOKING")
LOOK_TAKES = timedelta(seconds=40)
MOST_SHOWN = 50


def _now() -> datetime:
    return datetime.now(UTC)


# ───────────────────────── asking ─────────────────────────
def _place(
    db: Session, user: User, data: AskRequest
) -> tuple[uuid.UUID, Environment | None, Project | None]:
    """What the question is about. A deployment stands for its environment."""
    environment_id = data.environment_id
    if data.deployment_id is not None:
        deployment, _ = deployment_for(db, data.deployment_id, user)
        environment_id = deployment.environment_id
    if environment_id is not None:
        environment, project = environment_for(db, environment_id, user)
        return project.team_id, environment, project
    if data.team_id is None:
        raise NotFound("Say which environment or team the question is about.")
    require(db, user, data.team_id)
    return data.team_id, None, None


def _may_look_at(environment: Environment | None, permissions: frozenset[str]) -> list[LookKind]:
    if environment is None:
        return ["overview", "guide"]
    kinds: list[LookKind] = ["alerts", "deployments", "guide"]
    if "details" in permissions:
        kinds += ["application", "deployment", "environment", "metrics"]
        if environment.assistant_logs:
            kinds.append("logs")
    return sorted(kinds)


def ask(db: Session, user: User, data: AskRequest, request: Request | None = None) -> QuestionRead:
    team_id, environment, project = _place(db, user, data)
    if not db.get_one(Team, team_id).assistant:
        raise Conflict("The assistant is off for this team. An admin or owner can turn it on.")
    _limits(db, user, team_id)
    access = access_to(
        db, user, team_id, project_id=project.id if project else None, environment=environment
    )
    earlier = mine(db, user, data.after) if data.after else None
    may_look_at = _may_look_at(environment, access.permissions)
    first: list[LookKind] = [
        k for k in ("overview", "environment", "alerts", "deployments") if k in may_look_at
    ]
    if data.deployment_id is not None and "deployment" in may_look_at:
        first.append("deployment")
    about = (
        f"environment {environment.name} of {project.name}"
        if environment and project
        else "the team and all its environments"
    )
    row = AssistantQuestion(
        team_id=team_id,
        user_id=user.id,
        thread_id=earlier.thread_id if earlier else uuid.uuid4(),
        environment_id=environment.id if environment else None,
        deployment_id=data.deployment_id,
        question=data.question,
        about=about[:200],
        may_look_at=may_look_at,
        may_propose=environment is not None and "deploy" in access.permissions,
        # these answer half of all questions, and cost no round of thinking
        wanted=[{"kind": kind} for kind in first],
        status="LOOKING",
        created_at=_now(),
    )
    db.add(row)
    db.commit()
    return go_on(db, user, row.id, request)


def _limits(db: Session, user: User, team_id: uuid.UUID) -> None:
    most = settings.assistant_questions_per_day
    try:
        hit(db, f"team:{team_id}:assistant", most, 24 * 3600)
    except RateLimited as exc:
        db.rollback()
        raise RateLimited(
            f"Your team asked {most} questions today, and that is the most for a day.",
            details={"limit": most},
            retry_after=exc.retry_after,
        ) from None
    # a page that was closed leaves a question behind; one person has one at a time
    left = db.scalars(
        select(AssistantQuestion).where(
            AssistantQuestion.user_id == user.id, AssistantQuestion.status.in_(OPEN)
        )
    )
    for row in left:
        end(db, row, "FAILED", "You asked something else before this was answered.")


def end(db: Session, row: AssistantQuestion, status: str, message: str | None = None) -> None:
    """What was found goes as soon as nobody needs it."""
    row.status, row.error_message = status, message
    row.completed_at, row.held_until, row.wanted = _now(), None, []
    db.execute(delete(AssistantNote).where(AssistantNote.question_id == row.id))


# ───────────────────────── looking ─────────────────────────
def mine(db: Session, user: User, question_id: uuid.UUID) -> AssistantQuestion:
    row = db.get(AssistantQuestion, question_id)
    if row is None or row.user_id != user.id:
        raise NotFound("Question not found.")
    require(db, user, row.team_id)  # they may have left the team since
    return row


def go_on(
    db: Session, user: User, question_id: uuid.UUID, request: Request | None = None
) -> QuestionRead:
    """The question as it is now. When the assistant wants to look at something, that happens
    here, with the rights this person has at this moment."""
    row = mine(db, user, question_id)
    if row.status == "LOOKING" and _take(db, row):
        try:
            _look(db, user, row, request)
        finally:
            db.execute(
                update(AssistantQuestion)
                .where(AssistantQuestion.id == row.id)
                .values(held_until=None)
            )
            db.commit()
        db.refresh(row)
    return read(db, user, row)


def _take(db: Session, row: AssistantQuestion) -> bool:
    """Two tabs may wait for the same answer; one of them looks."""
    taken = db.scalar(
        update(AssistantQuestion)
        .where(
            AssistantQuestion.id == row.id,
            AssistantQuestion.status == "LOOKING",
            func.coalesce(AssistantQuestion.held_until, _now()) <= _now(),
        )
        .values(held_until=_now() + LOOK_TAKES)
        .returning(AssistantQuestion.id)
    )
    db.commit()
    return taken is not None


def _look(db: Session, user: User, row: AssistantQuestion, request: Request | None) -> None:
    environment = db.get(Environment, row.environment_id) if row.environment_id else None
    subject = Subject(db, user, environment, row.deployment_id, request)
    notes = list(
        db.scalars(
            select(AssistantNote)
            .where(AssistantNote.question_id == row.id)
            .order_by(AssistantNote.number)
        )
    )
    for note in notes:
        if note.found is None:
            _collect(db, user, row, note)
    db.commit()
    # one after the other, each kept at once: a look may commit or roll back by itself
    for number, wanted in enumerate(list(row.wanted), start=len(notes) + 1):
        look = Look.model_validate(wanted)
        _note(db, row, number, look, looks.take(subject, look))
        row.wanted = row.wanted[1:]
        db.commit()
    waiting = db.scalar(
        select(func.count()).where(
            AssistantNote.question_id == row.id, AssistantNote.found.is_(None)
        )
    )
    if not waiting:  # otherwise a server answers when it calls the next time
        row.status = "QUEUED"
    db.commit()


def _step(row: AssistantQuestion, note: AssistantNote, said: str) -> None:
    others = [step for step in row.steps if step["number"] != note.number]
    step = {"number": note.number, "kind": note.look["kind"], "text": said, "failed": note.failed}
    row.steps = sorted([*others, step], key=lambda one: one["number"])


def _note(
    db: Session, row: AssistantQuestion, number: int, look: Look, found: Found | CloudPilotError
) -> None:
    note = AssistantNote(
        question_id=row.id, number=number, look=look.model_dump(exclude_none=True), failed=False
    )
    if isinstance(found, CloudPilotError):
        note.found, note.failed = found.message, True
        _step(row, note, f"Could not look at the {look.kind}: {found.message}")
    else:
        note.found, note.reading_id = found.text(), found.reading_id
        note.deployments, note.pages = found.deployments, found.pages
        _step(row, note, found.said)
    db.add(note)
    db.flush()


def _collect(db: Session, user: User, row: AssistantQuestion, note: AssistantNote) -> None:
    """The answer of the customer's own server, if it called meanwhile."""
    assert note.reading_id is not None  # noqa: S101 - only these wait
    said = next(step["text"] for step in row.steps if step["number"] == note.number)
    try:
        reading = observe.collect(db, note.reading_id, user)
        if reading.state == "WAITING":
            return
        found = looks.from_reading(said, reading)
        note.found, said = found.text(), found.said
    except CloudPilotError as exc:
        note.found, note.failed = exc.message, True
        said = f"{said}: {exc.message}"
    note.reading_id = None
    _step(row, note, said)


# ───────────────────────── reading ─────────────────────────
def _page(reference: str) -> AnswerPage | None:
    slug, _, anchor = reference.partition("#")
    page = next((p for p in guide() if p.slug == slug), None)
    section = next((s for s in page.sections if s.anchor == anchor), None) if page else None
    return AnswerPage(page=slug, anchor=anchor, title=section.heading) if section else None


def read(db: Session, user: User, row: AssistantQuestion) -> QuestionRead:
    answer = None
    if row.answer is not None:
        said = Answer.model_validate(row.answer)
        answer = AnswerRead(
            text=said.text,
            certainty=said.certainty,
            because=said.because,
            pages=[page for one in said.pages if (page := _page(one))],
            by_rules=said.by_rules,
            suggestion=_suggestion(db, user, row, said),
        )
    return QuestionRead(
        id=row.id,
        thread_id=row.thread_id,
        environment_id=row.environment_id,
        deployment_id=row.deployment_id,
        question=row.question,
        about=row.about,
        status=row.status,
        steps=[StepRead(**step) for step in row.steps],
        answer=answer,
        error_message=row.error_message,
        created_at=row.created_at,
    )


def _suggestion(
    db: Session, user: User, row: AssistantQuestion, said: Answer
) -> SuggestionRead | None:
    environment = db.get(Environment, row.environment_id) if row.environment_id else None
    if said.proposal is None or environment is None or environment.archived_at is not None:
        return None
    if row.used_deployment_id is not None:
        return SuggestionRead(
            kind=said.proposal.kind,
            why=said.proposal.why,
            used_deployment_id=row.used_deployment_id,
        )
    return suggestion.read(db, environment, user, said.proposal)


def thread(db: Session, user: User, question_id: uuid.UUID) -> list[QuestionRead]:
    first = mine(db, user, question_id)
    rows = db.scalars(
        select(AssistantQuestion)
        .where(AssistantQuestion.thread_id == first.thread_id, AssistantQuestion.user_id == user.id)
        .order_by(AssistantQuestion.created_at)
        .limit(MOST_SHOWN)
    )
    return [read(db, user, row) for row in rows]


def forget(db: Session, user: User, question_id: uuid.UUID | None = None) -> None:
    """Delete one conversation, or everything this person ever asked. The caller of the second
    form commits: it is part of closing an account."""
    wanted = select(AssistantQuestion.id).where(AssistantQuestion.user_id == user.id)
    if question_id is not None:
        wanted = wanted.where(AssistantQuestion.thread_id == mine(db, user, question_id).thread_id)
    ids = list(db.scalars(wanted))
    db.execute(delete(AssistantNote).where(AssistantNote.question_id.in_(ids)))
    db.execute(delete(AssistantQuestion).where(AssistantQuestion.id.in_(ids)))
    if question_id is not None:
        db.commit()


# ───────────────────────── using a suggestion ─────────────────────────
def use_suggestion(
    db: Session, user: User, question_id: uuid.UUID, request: Request | None = None
) -> SuggestionUsed:
    row = mine(db, user, question_id)
    said = Answer.model_validate(row.answer) if row.answer else None
    if said is None or said.proposal is None or row.environment_id is None:
        raise NotFound("This answer suggests nothing.")
    if row.used_deployment_id is not None:
        raise Conflict("A plan was made from this already.")
    made = suggestion.use(db, row.environment_id, user, said.proposal, request)
    row.used_deployment_id = made
    deployment = db.get_one(Deployment, made)
    details: dict[str, Any] = {"kind": said.proposal.kind, "why": said.proposal.why}
    audit.record(
        db,
        team_id=row.team_id,
        action="ASSISTANT_SUGGESTION_USED",
        target_type="deployment",
        target_id=made,
        actor_user_id=user.id,
        request=audit.request_info(request),
        details=details,
    )
    db.commit()
    return SuggestionUsed(project_id=deployment.project_id, deployment_id=made)
