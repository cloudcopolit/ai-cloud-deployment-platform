"""Whose turn it is (ADR-087). Work of all teams waits in the same line, and a team with fifty
analyses must not keep a team with one waiting for all fifty. So the next job is that of the team
that had least of this line in the last hour; within a team, and between equals, the oldest first.
And one team has only some of its jobs worked on at once, so that long ones cannot take every
process."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, Select, Subquery, func, or_, select
from sqlalchemy.orm import InstrumentedAttribute, Session
from sqlalchemy.sql.roles import FromClauseRole

type Column = ColumnElement[Any] | InstrumentedAttribute[Any]
IN_THE_LAST = timedelta(hours=1)
_ONE_AT_A_TIME = 7_170_081  # any number; the lock of whoever chooses the next job


def _what_each_team_has(
    work: FromClauseRole,
    team: Column,
    started: Column,
    running: ColumnElement[bool],
) -> Subquery:
    since = datetime.now(UTC) - IN_THE_LAST
    return (
        select(
            team.label("team_id"),
            func.count().label("had"),
            func.count().filter(running).label("now"),
        )
        .select_from(work)
        .where(or_(started > since, running))
        .group_by(team)
        .subquery("busy")
    )


def in_turn[*Ts](
    db: Session,
    waiting: Select[*Ts],
    *,
    work: FromClauseRole,
    team: Column,
    started: Column,
    running: ColumnElement[bool],
    at_once: int,
    first: Sequence[Column] = (),
    then: Sequence[Column],
) -> Select[*Ts]:
    """The waiting jobs in the order in which their turn comes. ``work`` joins a job with whatever
    names its team, as ``waiting`` does. Whoever chooses holds a lock until the caller commits:
    otherwise two processes would count the same moment and give one team both places."""
    db.execute(select(func.pg_advisory_xact_lock(_ONE_AT_A_TIME)))
    busy = _what_each_team_has(work, team, started, running)
    return (
        waiting.outerjoin(busy, busy.c.team_id == team)
        .where(func.coalesce(busy.c.now, 0) < at_once)
        .order_by(*first, func.coalesce(busy.c.had, 0), *then)
        .limit(1)
    )
