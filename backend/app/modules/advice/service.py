"""Advice about the size of an environment, and the way from there to a plan. The plan is approved
like every other one."""

from __future__ import annotations

import uuid
from datetime import timedelta

from cloudpilot_ai.assistant import Change, Proposal
from fastapi import Request
from sqlalchemy.orm import Session

from app.core.errors import BadRequest
from app.models import Environment, User
from app.modules.advice import rules
from app.modules.advice.schemas import AdviceList, AdviceRead
from app.modules.assistant import suggestion
from app.modules.assistant.schemas import SuggestedChange
from app.modules.environments import service as environments
from app.modules.environments.lookup import environment_for, not_a_copy
from app.modules.environments.settings import merged
from app.modules.hours.schemas import WorkingHours
from app.modules.hours.schemas import stored as stored_hours
from app.modules.hours.service import read as read_hours
from app.modules.observe import service as observe
from app.modules.observe.schemas import Metrics, MetricsRequest

WEEK = MetricsRequest(hours=168)


def _proposal(changes: list[Change], why: str = "Advice from a week of numbers.") -> Proposal:
    return Proposal(kind="settings", changes=changes, why=why[:300])


def read(
    db: Session, environment_id: uuid.UUID, user: User, reading_id: uuid.UUID | None = None
) -> AdviceList:
    environment, _ = environment_for(db, environment_id, user, "details")
    not_a_copy(environment)
    reading = (
        observe.collect(db, reading_id, user)
        if reading_id
        else observe.read_metrics(db, environment.id, user, WEEK)
    )
    if reading.state != "DONE" or reading.metrics is None:
        state = "FAILED" if reading.state == "DONE" else reading.state
        return AdviceList(state=state, reading_id=reading.id, message=reading.message)
    span = rules.span_of(reading.metrics)
    return AdviceList(
        state="DONE",
        days=round(span / timedelta(days=1), 1),
        enough=span >= rules.ENOUGH,
        advice=_advice(db, environment, user, reading.metrics),
    )


def _advice(
    db: Session, environment: Environment, user: User, metrics: Metrics
) -> list[AdviceRead]:
    now = environments.estimate_settings(db, environment.id, user, {})
    billed = environment.server_id is None
    found = rules.advise(
        metrics,
        merged(environment.size, environment.settings, {}),  # type: ignore[arg-type]
        {one.name: one.worker for one in now.services},
        has_database=any(series.of == "database" for series in metrics.series),
        production=environment.size == "production",
        billed=billed,
        sleeps=stored_hours(environment.hours).on,
    )
    shown = []
    for advice in found:
        read = AdviceRead(
            key=advice.key,
            kind=advice.kind,
            title=advice.title,
            why=advice.why,
            wanted=advice.changes,
            changes=[],
        )
        if advice.kind == "hours":
            saves = read_hours(db, environment.id, user, like=_usual_hours()).saves_usd or 0
            if saves <= 0:
                continue
            read.monthly_before = now.monthly_usd
            read.monthly_after = round(now.monthly_usd - saves, 2)
        else:
            about = suggestion.read(db, environment, user, _proposal(advice.changes, advice.why))
            if about is None:  # the settings would not take it
                continue
            read.changes = [SuggestedChange.model_validate(change) for change in about.changes]
            read.monthly_before, read.monthly_after = about.monthly_before, about.monthly_after
            read.not_possible = about.not_possible
            if advice.kind == "smaller" and not _is_cheaper(read):
                continue
        shown.append(read)
    return shown


def _is_cheaper(read: AdviceRead) -> bool:
    return (read.monthly_before or 0) - (read.monthly_after or 0) >= 1


def _usual_hours() -> WorkingHours:
    """Working days from eight to eight, to say what it is about."""
    rule = stored_hours(None)
    return rule.model_copy(update={"on": True})


def use(
    db: Session,
    environment_id: uuid.UUID,
    user: User,
    changes: list[Change],
    request: Request | None = None,
) -> uuid.UUID:
    """The settings are changed and a plan is made. Nothing at the customer changes before
    somebody approves it."""
    environment, _ = environment_for(db, environment_id, user, "deploy")
    if environment.preview_of_id is not None:
        raise BadRequest("A copy takes its size from its rule.")
    return suggestion.use(db, environment.id, user, _proposal(changes), request)
