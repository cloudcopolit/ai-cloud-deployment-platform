"""The thinking part of the assistant, in a thread of its own: somebody waits for the answer, and
an analysis may take minutes. It reads a question and the notes, asks the language model, and
writes down either what to look at next or the answer. It never looks itself."""

from __future__ import annotations

import logging
import threading
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from cloudpilot_ai.assistant import Look, Note, Question, Step, next_step, without_a_model
from cloudpilot_ai.contracts import ErrorCode
from cloudpilot_ai.errors import AgentError
from cloudpilot_ai.ports import LLMGateway
from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.turns import in_turn
from app.db.session import SessionLocal
from app.integrations.llm import gateway_for
from app.models import AssistantNote, AssistantQuestion
from app.modules.assistant.service import end

logger = logging.getLogger("cloudpilot.assistant")
PAUSE_S = 1.0
THINKING_TAKES = timedelta(minutes=2)
MOST_ATTEMPTS = 3

Gateways = Callable[[Session, AssistantQuestion], LLMGateway]


def _gateway(db: Session, row: AssistantQuestion) -> LLMGateway:
    return gateway_for(db, row.team_id)


def _claim(db: Session) -> AssistantQuestion | None:
    """The question whose turn it is, also one whose worker died while it thought."""
    now = datetime.now(UTC)
    thinks = and_(AssistantQuestion.status == "THINKING", AssistantQuestion.held_until > now)
    waiting = in_turn(
        db,
        select(AssistantQuestion).where(
            AssistantQuestion.status.in_(["QUEUED", "THINKING"]),
            func.coalesce(AssistantQuestion.held_until, now) <= now,
        ),
        work=AssistantQuestion.__table__,
        team=AssistantQuestion.team_id,
        # one that still waits did not have its turn
        started=case((AssistantQuestion.status != "QUEUED", AssistantQuestion.created_at)),
        running=thinks,
        at_once=settings.team_questions_at_once,
        then=(AssistantQuestion.created_at,),
    )
    row = db.scalar(waiting.with_for_update(skip_locked=True, of=AssistantQuestion))
    if row is None:
        db.rollback()
        return None
    row.attempts = row.attempts + 1 if row.status == "THINKING" else 1
    row.status, row.held_until = "THINKING", now + THINKING_TAKES
    db.commit()
    return row


def _question(db: Session, row: AssistantQuestion) -> Question:
    earlier = db.scalars(
        select(AssistantQuestion)
        .where(
            AssistantQuestion.thread_id == row.thread_id,
            AssistantQuestion.status == "DONE",
            AssistantQuestion.created_at < row.created_at,
        )
        .order_by(AssistantQuestion.created_at.desc())
        .limit(3)
    )
    before = tuple((one.question, str((one.answer or {}).get("text", ""))) for one in earlier)
    return Question(
        text=row.question,
        about=row.about,
        before=before[::-1],
        may_look_at=frozenset(row.may_look_at),  # type: ignore[arg-type]
        may_propose=row.may_propose,
    )


def _notes(db: Session, row: AssistantQuestion) -> list[Note]:
    rows = db.scalars(
        select(AssistantNote)
        .where(AssistantNote.question_id == row.id, AssistantNote.found.is_not(None))
        .order_by(AssistantNote.number)
    )
    return [
        Note(
            number=note.number,
            look=Look.model_validate(note.look),
            found=note.found or "",
            failed=note.failed,
            deployments=tuple(note.deployments),
            pages=tuple(note.pages),
        )
        for note in rows
    ]


def _think(question: Question, notes: list[Note], round_: int, llm: LLMGateway) -> Step:
    if not llm.available:
        return without_a_model(question, notes)
    try:
        return next_step(question, notes, round_=round_, llm=llm)
    except AgentError as exc:
        if exc.info.code is ErrorCode.LLM_INVALID_OUTPUT:
            raise
        logger.warning("assistant_without_model", extra={"context": {"code": exc.info.code}})
        return without_a_model(question, notes)


def _still(db: Session, question_id: uuid.UUID) -> AssistantQuestion | None:
    """The question after a while of thinking: the person may have deleted it meanwhile, or
    asked something else."""
    return db.scalar(
        select(AssistantQuestion)
        .where(AssistantQuestion.id == question_id, AssistantQuestion.status == "THINKING")
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def think_once(db: Session, gateways: Gateways = _gateway) -> bool:
    """One round of one question. False when nobody waits."""
    row = _claim(db)
    if row is None:
        return False
    if row.attempts > MOST_ATTEMPTS:
        end(db, row, "FAILED", "The assistant could not finish this. Ask again.")
        db.commit()
        return True
    id_, question, notes, round_ = row.id, _question(db, row), _notes(db, row), row.round
    llm = gateways(db, row)
    db.commit()  # nothing is held while the model thinks
    step: Step | None
    try:
        step = _think(question, notes, round_, llm)
    except AgentError:
        step = None
    now = _still(db, id_)
    if now is None:
        db.rollback()
        return True
    if step is None:
        end(db, now, "FAILED", "The language model gave an answer that does not fit. Ask again.")
    elif step.answer is not None:
        now.answer = step.answer.model_dump(mode="json")
        end(db, now, "DONE")
    else:
        now.wanted = [look.model_dump(mode="json", exclude_none=True) for look in step.looks]
        now.round, now.status, now.held_until, now.attempts = round_ + 1, "LOOKING", None, 0
    db.commit()
    return True


def start(stop: threading.Event) -> threading.Thread:
    def run() -> None:
        while not stop.is_set():
            try:
                with SessionLocal() as db:
                    worked = think_once(db)
            except Exception:  # one question must not end the thread; it is tried again
                logger.exception("assistant_crashed")
                worked = False
            if not worked:
                stop.wait(PAUSE_S)

    thread = threading.Thread(target=run, name="assistant", daemon=True)
    thread.start()
    return thread
