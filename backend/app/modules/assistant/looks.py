"""What the assistant can look at. Each look runs in a request of the person who asked, through the
services their own pages use, so it shows nothing they could not open themselves."""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from cloudpilot_ai.architecture.presets import DATABASE_CLASSES, FARGATE_SIZES
from cloudpilot_ai.assistant import Look
from cloudpilot_ai.assistant.contracts import LookKind
from fastapi import Request
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BadRequest, CloudPilotError, NotFound, UpstreamError
from app.models import Alert, Commit, Deployment, Environment, User
from app.modules.deployments import queries
from app.modules.environments import service as environments
from app.modules.environments import variables
from app.modules.guide import service as guide
from app.modules.observe import service as observe
from app.modules.observe.schemas import (
    Logs,
    LogsRequest,
    Metrics,
    MetricsRequest,
    Reading,
)
from app.modules.overview import service as overview

logger = logging.getLogger("cloudpilot.assistant")
MOST_LINES, LONGEST_LINE = 80, 300
_HOURS = (1, 6, 24)


@dataclass(frozen=True)
class Found:
    said: str  # for people: what was looked at
    data: Mapping[str, Any] | None  # None: the server answers later
    deployments: list[str] = field(default_factory=list)
    pages: list[str] = field(default_factory=list)
    reading_id: uuid.UUID | None = None

    def text(self) -> str | None:
        if self.data is None:
            return None
        return json.dumps(self.data, ensure_ascii=False, default=str, separators=(",", ":"))


@dataclass(frozen=True)
class Subject:
    db: Session
    user: User
    environment: Environment | None
    deployment_id: uuid.UUID | None = None
    request: Request | None = None

    def here(self) -> Environment:
        if self.environment is None:
            raise NotFound("The question is not about one environment.")
        return self.environment


def _short(id_: uuid.UUID) -> str:
    return id_.hex[:8]


# ───────────────────────── the environment and its code ─────────────────────────
def _environment(subject: Subject, _: Look) -> Found:
    db, environment = subject.db, subject.here()
    read = environments.get_environment(db, environment.id, subject.user)
    now = environments.estimate_settings(db, environment.id, subject.user, {})
    known = variables.read_variables(db, environment.id, subject.user)
    s = read.settings
    data = {
        "name": read.name,
        "size": read.size,
        "runs_on": "the customer's own server" if read.server_id else f"AWS {now.region}",
        "services": [
            {"name": one.name, "worker": one.worker, **one.size.model_dump()}
            for one in now.services
        ],
        "database": now.database and {"engine": now.database, **s.database.model_dump()},
        "cache": now.cache and s.cache.model_dump(),
        "open_to": "everybody" if s.access == "public" else s.allowed_cidrs,
        "outgoing_ports": [443, *s.egress_ports],
        "price_usd_a_month": None if read.server_id else now.monthly_usd,
        "budget_usd_a_month": s.monthly_budget_usd,
        "memory_mb_on_the_server": now.memory_mb,
        "not_live_yet": read.pending_settings,
        "variables": [{"name": v.name, "kind": v.kind} for v in known.variables],
        "variables_the_code_reads_without_a_value": known.missing,
        "possible": {
            "memory_mb_by_cpu": FARGATE_SIZES,
            "database_size": DATABASE_CLASSES,
            "copies": "1 to 20 always, up to 50 under load",
        },
    }
    return Found("Read the settings of the environment", data)


def _application(subject: Subject, _: Look) -> Found:
    report = variables.newest_report(subject.db, subject.here().project_id) or {}
    services = [
        {
            key: one.get(key)
            for key in ("name", "type", "language", "framework", "port", "health_endpoint")
        }
        for one in report.get("services", [])
    ]
    data = {
        "summary": report.get("summary"),
        "services": services,
        "data_stores": [one.get("engine") for one in report.get("data_stores", [])],
        "warnings": [one.get("message") for one in report.get("warnings", [])][:10],
    }
    return Found("Read what the analysis found in the code", data)


def _alerts(subject: Subject, _: Look) -> Found:
    environment = subject.here()
    rows = subject.db.scalars(
        select(Alert)
        .where(Alert.environment_id == environment.id)
        .order_by(Alert.opened_at.desc())
        .limit(15)
    ).all()
    # read through the service, so that the rights are the ones of the page
    watched = environments.get_environment(subject.db, environment.id, subject.user).settings.alerts
    wrong = [{"text": a.message, "since": a.opened_at} for a in rows if a.status == "OPEN"]
    data = {
        "open": wrong,
        "over": [
            {"text": a.message, "from": a.opened_at, "to": a.closed_at}
            for a in rows
            if a.status != "OPEN"
        ],
        "watched": watched.model_dump(),
    }
    return Found(f"Looked at the alerts: {len(wrong) or 'none'} open", data)


# ───────────────────────── deployments ─────────────────────────
def _deployments(subject: Subject, _: Look) -> Found:
    environment = subject.here()
    rows = subject.db.execute(
        select(Deployment, Commit)
        .join(Commit, Commit.id == Deployment.commit_id)
        .where(Deployment.environment_id == environment.id)
        .order_by(Deployment.created_at.desc(), Deployment.id.desc())
        .limit(10)
    ).all()
    listed = [
        {
            "id": _short(d.id),
            "status": d.status,
            "commit": commit.sha[:7],
            "message": (commit.message or "").split("\n")[0][:100],
            "asked": d.created_at,
            "ended": d.completed_at,
            "error_code": d.error_code,
            "error": d.error_message,
        }
        for d, commit in rows
    ]
    said = f"Looked at the last {len(listed)} deployments" if listed else "Nothing was deployed yet"
    return Found(said, {"deployments": listed}, [_short(d.id) for d, _ in rows])


def one_deployment(subject: Subject, short: str | None) -> Deployment:
    """By the short id a look has shown, or the one the page was about; only of this place."""
    query = select(Deployment).where(Deployment.environment_id == subject.here().id)
    rows = subject.db.scalars(query.order_by(Deployment.created_at.desc()).limit(200)).all()
    wanted = short or (_short(subject.deployment_id) if subject.deployment_id else None)
    found = next((d for d in rows if wanted is None or _short(d.id) == wanted), None)
    if found is None:
        raise NotFound("This environment has no such deployment.")
    return found


def _deployment(subject: Subject, look: Look) -> Found:
    d = queries.get_deployment(
        subject.db, one_deployment(subject, look.deployment).id, subject.user
    )
    steps = [
        {
            "step": step.step_type,
            "status": step.status,
            "error": step.error_message,
            "last_lines": [
                str(line)[:LONGEST_LINE]
                for line in ((step.output_data or {}).get("log_tail") or [])[-40:]
            ]
            if step.status == "FAILED"
            else None,
        }
        for step in d.steps
        if step.status != "QUEUED"
    ]
    plan = d.plan_summary or {}
    data = {
        "id": _short(d.id),
        "status": d.status,
        "commit": d.commit_sha[:7],
        "error_code": d.error_code,
        "error": d.error_message,
        "steps": steps,
        "plan": {key: plan.get(key) for key in ("add", "change", "replace", "destroy")},
        "rules_broken": [r["message"] for r in d.policy_results or [] if not r["passed"]],
    }
    return Found(f"Read the steps of release {d.commit_sha[:7]}", data, [_short(d.id)])


# ───────────────────────── logs and metrics ─────────────────────────
def _span(minutes: int) -> str:
    if minutes % 60:
        return f"{minutes} minutes"
    return "hour" if minutes == 60 else f"{minutes // 60} hours"


def _logs(subject: Subject, look: Look) -> Found:
    minutes = look.minutes or 60
    now = datetime.now(UTC)
    ask = LogsRequest(
        service=look.service,
        since=now - timedelta(minutes=minutes),
        until=now,
        search=look.text,
        limit=MOST_LINES,
        health_checks=bool(look.text),  # they would push out what happened
    )
    reading = observe.read_logs(subject.db, subject.here().id, subject.user, ask, subject.request)
    about = f" for “{look.text}”" if look.text else ""
    return from_reading(f"Read the logs of the last {_span(minutes)}{about}", reading)


def _metrics(subject: Subject, look: Look) -> Found:
    hours = next((h for h in _HOURS if h * 60 >= (look.minutes or 360)), _HOURS[-1])
    ask = MetricsRequest(hours=hours)
    reading = observe.read_metrics(subject.db, subject.here().id, subject.user, ask)
    return from_reading(f"Looked at the metrics of the last {_span(hours * 60)}", reading)


def _of_logs(logs: Logs) -> dict[str, Any]:
    return {
        "lines": [
            f"{line.at:%m-%d %H:%M:%S} {line.service}: {line.text[:LONGEST_LINE]}"
            for line in logs.lines
        ],
        "there_were_more": logs.more,
    }


def _of_metrics(metrics: Metrics) -> dict[str, Any]:
    """Each line as a few numbers: a model reads those better than four hundred points."""
    found = []
    for series in metrics.series:
        values = [value for _, value in series.points]
        if not values:
            continue
        part = max(1, len(values) // 10)
        found.append(
            {
                "what": series.name,
                "of": series.of,
                "unit": series.unit,
                "now": round(values[-1], 2),
                "smallest": round(min(values), 2),
                "largest": round(max(values), 2),
                "over_time": [
                    round(max(values[i : i + part]), 2) for i in range(0, len(values), part)
                ],
            }
        )
    return {"series": found, "over_time_means": "the largest value of each tenth of the time"}


def from_reading(said: str, reading: Reading) -> Found:
    if reading.state == "WAITING":
        return Found(said, None, reading_id=reading.id)
    if reading.state == "FAILED":
        raise NotFound(reading.message or "The server did not answer.")
    if reading.logs is not None:
        lines = len(reading.logs.lines)
        counted = f"{lines} line{'' if lines == 1 else 's'}" if lines else "no line"
        return Found(f"{said}: {counted}", _of_logs(reading.logs))
    assert reading.metrics is not None  # noqa: S101 - a reading that is done has one of the two
    return Found(said, _of_metrics(reading.metrics))


# ───────────────────────── everything, and the guide ─────────────────────────
def _overview(subject: Subject, _: Look) -> Found:
    read = overview.read(subject.db, subject.user)
    data = {
        "needs_a_look": [
            {
                "project": a.project_name,
                "environment": a.environment.name,
                "text": a.text,
                "since": a.since,
            }
            for a in read.attention[:20]
        ],
        "plans_that_wait": len(read.waiting),
        "environments": [
            {
                "project": e.project_name,
                "environment": e.environment.name,
                "health": e.health.state,
                "price_usd_a_month": e.monthly_usd,
            }
            for e in read.environments[:50]
        ],
    }
    return Found("Looked at the overview", data)


def _guide(subject: Subject, look: Look) -> Found:
    found = guide.find(subject.db, look.text or "getting started")[:4]
    pages = [f"{p.page}#{p.anchor}" for p in found]
    data = {
        "passages": [
            {"page": page, "heading": p.heading, "text": p.text[:1200]}
            for page, p in zip(pages, found, strict=True)
        ]
    }
    return Found(f"Searched the guide for “{look.text}”", data, pages=pages)


_LOOKS: dict[LookKind, Callable[[Subject, Look], Found]] = {
    "environment": _environment,
    "application": _application,
    "alerts": _alerts,
    "deployments": _deployments,
    "deployment": _deployment,
    "logs": _logs,
    "metrics": _metrics,
    "overview": _overview,
    "guide": _guide,
}


def take(subject: Subject, look: Look) -> Found | CloudPilotError:
    """An error is an answer too: the assistant reads why it could not look."""
    try:
        return _LOOKS[look.kind](subject, look)
    except ValidationError:  # a model asked for a service whose name cannot exist, for example
        return BadRequest("This cannot be looked up as it was asked.")
    except CloudPilotError as exc:
        return exc
    except Exception:  # one look that breaks must not take the answer with it
        logger.exception("assistant_look_crashed", extra={"context": {"kind": look.kind}})
        subject.db.rollback()
        return UpstreamError("It could not be read right now.")
