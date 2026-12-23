"""What an app can do for the person who connected it (ADR-078). Every tool goes through the
services behind that person's own pages, so it shows nothing they could not open, and the only
thing it can start is a plan, which waits for somebody to approve it on CloudPilot's page. There is
no tool that approves, deploys, destroys, or reads the value of a variable."""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from cloudpilot_ai.analysis.secrets import redact
from cloudpilot_ai.assistant import Change, Look, Proposal
from cloudpilot_ai.assistant.contracts import LookKind
from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import BadRequest, CloudPilotError, Conflict, NotFound
from app.models import Environment, User
from app.modules.advice import service as advice
from app.modules.assistant import looks, suggestion
from app.modules.assistant.looks import Subject
from app.modules.observe import service as observe
from app.modules.overview import service as overview

logger = logging.getLogger("cloudpilot.mcp")
MOST_CHARACTERS = 40_000


class NeedsMore(Exception):
    """The person let the app read, and this is more."""


class Nothing(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Place(Nothing):
    environment: str = Field(
        max_length=300,
        description="As list_environments names it, like Bookshop/staging",
    )


class OneDeployment(Place):
    deployment: str = Field(
        pattern=r"^[0-9a-f]{8}$", description="The id from list_deployments, eight characters"
    )


class LogsOf(Place):
    text: str | None = Field(
        None, max_length=200, description="Only lines that contain this, as written"
    )
    service: str | None = Field(None, max_length=64, description="Only this service")
    minutes: int = Field(60, ge=5, le=1440, description="How far back")


class NumbersOf(Place):
    minutes: int = Field(360, ge=60, le=1440, description="How far back")


class Asked(Nothing):
    reading: uuid.UUID = Field(description="The number an earlier answer gave")


class Words(Nothing):
    question: str = Field(min_length=3, max_length=200)


class Wanted(Place):
    kind: Literal["settings", "go_back", "deploy_again"] = Field(
        description="settings: change the size and release again. go_back: to an earlier release "
        "that worked. deploy_again: the same release once more"
    )
    changes: list[Change] = Field(
        default_factory=list,
        max_length=4,
        description="For settings. cpu in units (1024 is one processor), memory in MB; "
        "get_environment says what is possible",
    )
    deployment: str | None = Field(
        None, pattern=r"^[0-9a-f]{8}$", description="For go_back: the release to return to"
    )
    why: str = Field(
        min_length=5, max_length=300, description="The reason, for the person who approves"
    )

    def proposal(self) -> Proposal:
        return Proposal(
            kind=self.kind, changes=self.changes, deployment=self.deployment, why=self.why
        )


@dataclass(frozen=True)
class Caller:
    db: Session
    user: User
    request: Request | None


# ───────────────────────── places ─────────────────────────
def _slug(name: str) -> str:
    return "-".join(name.lower().split())


def _subject(caller: Caller, place: str) -> Subject:
    known = {
        f"{one.project_name}/{one.environment.name}": one.environment.id
        for one in overview.read(caller.db, caller.user).environments
    }
    found = [id_ for name, id_ in known.items() if _slug(name) == _slug(place)]
    if len(found) != 1:
        names = ", ".join(sorted(known)[:20]) or "none yet"
        raise NotFound(f"There is no environment “{place[:80]}”. There are: {names}.")
    return Subject(
        caller.db, caller.user, caller.db.get_one(Environment, found[0]), request=caller.request
    )


def _page(environment: Environment, deployment: uuid.UUID | None = None) -> str:
    project = f"{settings.frontend_url}/projects/{environment.project_id}"
    if deployment:
        return f"{project}/deployments/{deployment}"
    return f"{project}/environments/{environment.id}"


def _look(caller: Caller, place: str | None, look: Look) -> dict[str, Any]:
    subject = _subject(caller, place) if place else Subject(caller.db, caller.user, None)
    found = looks.take(subject, look)
    if isinstance(found, CloudPilotError):
        raise found
    if found.data is None:
        return _waits(found.reading_id)
    return dict(found.data)


def _waits(reading_id: uuid.UUID | None) -> dict[str, Any]:
    return {
        "waiting_for": "the customer's own server, which answers within some seconds",
        "then_call": "read_answer",
        "reading": reading_id,
    }


# ───────────────────────── reading ─────────────────────────
def _list(caller: Caller, _: Nothing) -> dict[str, Any]:
    read = overview.read(caller.db, caller.user)
    return {
        "environments": [
            {
                "environment": f"{one.project_name}/{one.environment.name}",
                "health": one.health.state,
                "address": one.url,
                "price_usd_a_month": one.monthly_usd,
            }
            for one in read.environments[:100]
        ],
        "needs_a_look": [
            {
                "environment": f"{one.project_name}/{one.environment.name}",
                "what": one.text,
                "since": one.since,
            }
            for one in read.attention[:20]
        ],
        "plans_that_wait_for_a_person": len(read.waiting),
    }


def _environment(caller: Caller, asked: Place) -> dict[str, Any]:
    subject = _subject(caller, asked.environment)
    parts: dict[str, Any] = {"page": _page(subject.here())}
    kinds: tuple[LookKind, ...] = ("environment", "application", "alerts")
    for key in kinds:
        found = looks.take(subject, Look(kind=key))
        if key == "environment" and isinstance(found, CloudPilotError):
            raise found
        parts[key] = found.message if isinstance(found, CloudPilotError) else found.data
    return parts


def _deployments(caller: Caller, asked: Place) -> dict[str, Any]:
    return _look(caller, asked.environment, Look(kind="deployments"))


def _deployment(caller: Caller, asked: OneDeployment) -> dict[str, Any]:
    subject = _subject(caller, asked.environment)
    row = looks.one_deployment(subject, asked.deployment)
    found = _look(caller, asked.environment, Look(kind="deployment", deployment=asked.deployment))
    return {"page": _page(subject.here(), row.id), **found}


def _logs(caller: Caller, asked: LogsOf) -> dict[str, Any]:
    if not _subject(caller, asked.environment).here().assistant_logs:
        # the same consent as for our own assistant: the lines go to a language model
        raise Conflict(
            "Log lines of this environment may not go to a language model. An admin can allow it "
            "on the environment's page, under Size and access."
        )
    look = Look(kind="logs", text=asked.text, service=asked.service, minutes=asked.minutes)
    return _look(caller, asked.environment, look)


def _metrics(caller: Caller, asked: NumbersOf) -> dict[str, Any]:
    return _look(caller, asked.environment, Look(kind="metrics", minutes=asked.minutes))


def _answer(caller: Caller, asked: Asked) -> dict[str, Any]:
    reading = observe.collect(caller.db, asked.reading, caller.user)
    found = looks.from_reading("", reading)
    return dict(found.data) if found.data is not None else _waits(found.reading_id)


def _guide(caller: Caller, asked: Words) -> dict[str, Any]:
    return _look(caller, None, Look(kind="guide", text=asked.question))


def _advice(caller: Caller, asked: Place) -> dict[str, Any]:
    environment = _subject(caller, asked.environment).here()
    read = advice.read(caller.db, environment.id, caller.user)
    if read.state != "DONE":
        raise Conflict(read.message or "A server is asked on the page of the environment only.")
    return {
        "days_with_numbers": read.days,
        "enough": read.enough,
        "advice": [
            one.model_dump(mode="json", exclude={"key", "wanted"})
            | {"for_make_plan": [c.model_dump(exclude_none=True) for c in one.wanted]}
            for one in read.advice
        ],
        "page": _page(environment),
    }


# ───────────────────────── a plan ─────────────────────────
def _preview(caller: Caller, asked: Wanted) -> dict[str, Any]:
    subject = _subject(caller, asked.environment)
    read = suggestion.read(caller.db, subject.here(), caller.user, asked.proposal())
    if read is None:
        raise BadRequest(
            "This does not fit here. get_environment says which sizes are possible and which "
            "services there are; list_deployments says which releases worked."
        )
    return read.model_dump(mode="json", exclude_none=True)


def _plan(caller: Caller, asked: Wanted) -> dict[str, Any]:
    token = caller.user.token
    if token is None or not {"deploy", "environments"} & token.permissions:
        raise NeedsMore
    environment = _subject(caller, asked.environment).here()
    made = suggestion.use(caller.db, environment.id, caller.user, asked.proposal(), caller.request)
    return {
        "made": "A plan is being made. Nothing has changed yet.",
        "deployment": made.hex[:8],
        "next": "A person reads the plan with its price and approves or rejects it on this page. "
        "It cannot be approved from here.",
        "page": _page(environment, made),
    }


# ───────────────────────── the list ─────────────────────────
@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    says: str
    takes: type[BaseModel]
    run: Callable[[Caller, Any], dict[str, Any]]
    reads: bool = True


_TOOLS = (
    Tool(
        "list_environments",
        "List environments",
        "Every environment the person may see, with its health, address and price, and what needs "
        "a look. Begin here: the other tools need the names from this one.",
        Nothing,
        _list,
    ),
    Tool(
        "get_environment",
        "Look at an environment",
        "Sizes, services, database, price, names of variables, open alerts, what the analysis "
        "found in the code, and which sizes are possible.",
        Place,
        _environment,
    ),
    Tool(
        "list_deployments",
        "List deployments",
        "The last ten deployments of an environment with their state and error.",
        Place,
        _deployments,
    ),
    Tool(
        "get_deployment",
        "Look at a deployment",
        "Its steps, the last lines of a step that failed, what the plan adds, changes and "
        "destroys, and the page where a person decides.",
        OneDeployment,
        _deployment,
    ),
    Tool(
        "read_logs",
        "Read logs",
        "Lines the application wrote. Only where an admin allowed that they go to a language "
        "model.",
        LogsOf,
        _logs,
    ),
    Tool(
        "read_metrics",
        "Read metrics",
        "Processor, memory, requests, errors and database numbers over time.",
        NumbersOf,
        _metrics,
    ),
    Tool(
        "read_answer",
        "Read the answer of a server",
        "Logs or metrics of a customer's own server arrive some seconds after they were asked "
        "for. Can be read once.",
        Asked,
        _answer,
    ),
    Tool(
        "get_advice",
        "Ask whether the size fits",
        "Whether an environment is too small, too large or runs for nobody, from a week of its "
        "numbers.",
        Place,
        _advice,
    ),
    Tool(
        "search_guide",
        "Search the guide",
        "CloudPilot's own guide: how to do something, and what an error code means.",
        Words,
        _guide,
    ),
    Tool(
        "preview_change",
        "Preview a change",
        "What a change would be: values before and after, and the price a month. Changes nothing.",
        Wanted,
        _preview,
    ),
    Tool(
        "make_plan",
        "Make a plan",
        "Saves the change and makes a plan. Nothing that runs changes: a person has to approve "
        "the plan on CloudPilot's page, which the answer links to. Give them that link.",
        Wanted,
        _plan,
        reads=False,
    ),
)
_BY_NAME = {tool.name: tool for tool in _TOOLS}


def _schema(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()
    schema.pop("title", None)
    schema.pop("description", None)
    return schema


def described() -> list[dict[str, Any]]:
    return [
        {
            "name": tool.name,
            "title": tool.title,
            "description": tool.says,
            "inputSchema": _schema(tool.takes),
            "annotations": {
                "readOnlyHint": tool.reads,
                "destructiveHint": False,
                "idempotentHint": tool.reads,
                "openWorldHint": False,
            },
        }
        for tool in _TOOLS
    ]


def run(caller: Caller, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """An error is an answer too: the model reads it and can do better."""
    tool = _BY_NAME[name]
    failed = True
    try:
        said = json.dumps(
            tool.run(caller, tool.takes.model_validate(arguments)),
            ensure_ascii=False,
            default=str,
            separators=(",", ":"),
        )
        failed = False
    except ValidationError as exc:
        said = "; ".join(
            f"{'.'.join(map(str, e['loc'])) or 'arguments'}: {e['msg']}" for e in exc.errors()[:5]
        )
    except CloudPilotError as exc:
        caller.db.rollback()
        said = exc.message
    except NeedsMore:
        raise
    except Exception:
        logger.exception("mcp_tool_crashed", extra={"context": {"tool": name}})
        caller.db.rollback()
        said = "It could not be done right now."
    said = redact(said)
    if len(said) > MOST_CHARACTERS:
        said = f"{said[:MOST_CHARACTERS]}… (cut: ask for less)"
    return {"content": [{"type": "text", "text": said}], "isError": failed}
