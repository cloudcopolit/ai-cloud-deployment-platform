"""What goes in and out of the assistant. A model can fill these forms and nothing else."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from cloudpilot_ai.contracts import Strict

LookKind = Literal[
    "environment",  # size, copies, database, price, what may be chosen
    "application",  # what the analysis found in the code
    "alerts",
    "deployments",
    "deployment",  # one of them, with its steps
    "logs",
    "metrics",
    "overview",  # every environment, for questions about no particular one
    "guide",
]
ShortId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{8}$")]


class Look(Strict):
    """One thing to look at."""

    kind: LookKind
    # logs: words that a line contains, as written; guide: what to search for
    text: str | None = Field(None, max_length=200)
    service: str | None = Field(None, max_length=64)  # logs
    minutes: int | None = Field(None, ge=5, le=1440)  # logs and metrics: how far back
    deployment: ShortId | None = None


Setting = Literal[
    "cpu",
    "memory",
    "copies_min",
    "copies_max",
    "database_size",
    "database_storage_max_gb",
    "outgoing_port",
]


class Change(Strict):
    setting: Setting
    service: str | None = Field(None, max_length=64)  # for the size of one service
    to: str = Field(min_length=1, max_length=40)


class Proposal(Strict):
    """Something a person can turn into a plan. The plan is approved like every other one."""

    kind: Literal["settings", "go_back", "deploy_again"]
    changes: list[Change] = Field(default_factory=list, max_length=4)
    deployment: ShortId | None = None  # go_back: to this one
    why: str = Field(min_length=1, max_length=300)


class Reply(Strict):
    """Either things to look at, or an answer."""

    looks: list[Look] = Field(default_factory=list, max_length=3)
    answer: str | None = Field(None, max_length=4000)
    # "shown": the data says so; "likely": it fits; "unknown": the data does not say
    certainty: Literal["shown", "likely", "unknown"] | None = None
    because: list[int] = Field(default_factory=list, max_length=8)  # numbers of looks
    pages: list[str] = Field(
        default_factory=list, max_length=4
    )  # of the guide, as a look gave them
    proposal: Proposal | None = None


@dataclass(frozen=True)
class Note:
    """What a look found. ``found`` is text from outside: logs, names, messages."""

    number: int
    look: Look
    found: str
    failed: bool = False
    deployments: tuple[str, ...] = ()  # short ids that were shown
    pages: tuple[str, ...] = ()  # pages of the guide that were shown


@dataclass(frozen=True)
class Question:
    text: str
    about: str  # what the page showed: "environment production of Bookshop", for example
    before: tuple[tuple[str, str], ...] = ()  # earlier questions and answers, oldest first
    may_look_at: frozenset[LookKind] = field(default_factory=frozenset)
    may_propose: bool = False


class Answer(Strict):
    text: str
    certainty: Literal["shown", "likely", "unknown"]
    because: list[int] = Field(default_factory=list)
    pages: list[str] = Field(default_factory=list)
    proposal: Proposal | None = None
    by_rules: bool = False  # no model was asked


@dataclass(frozen=True)
class Step:
    """What happens next: exactly one of the two."""

    looks: tuple[Look, ...] = ()
    answer: Answer | None = None
