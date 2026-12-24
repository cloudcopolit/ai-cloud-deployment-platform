"""What an application said and how it is doing. CloudPilot shows it and keeps none of it
(ADR-063). An agent answers with the same shapes (go/internal/agent/observe.go)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

MOST_LINES = 500
LONGEST_LINE = 2000
Service = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")]
Unit = Literal["percent", "count", "megabytes", "milliseconds", "per_minute"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LogsQuestion(_Strict):
    """The newest lines of a time span, oldest first."""

    service: Service | None = None  # all of them
    since: AwareDatetime | None = None  # an hour ago
    until: AwareDatetime | None = None  # now
    search: str | None = Field(None, min_length=1, max_length=200)  # as written, no pattern
    limit: int = Field(200, ge=1, le=MOST_LINES)

    @model_validator(mode="after")
    def _a_span(self) -> LogsQuestion:
        self.until = self.until or datetime.now(UTC)
        self.since = self.since or self.until - timedelta(hours=1)
        if self.since >= self.until:
            raise ValueError("since has to be before until")
        return self


class LogsRequest(LogsQuestion):
    # the balancer asks every service every few seconds, and most of them write that down
    health_checks: bool = True


class MetricsRequest(_Strict):
    hours: Literal[1, 6, 24, 72, 168] = 6


class LogLine(_Strict):
    at: AwareDatetime
    service: str = Field(max_length=64)
    copy_id: str = Field(max_length=64)  # which copy of the service said it
    text: str = Field(max_length=LONGEST_LINE)


class Logs(_Strict):
    lines: list[LogLine] = Field(max_length=MOST_LINES)
    more: bool = False  # there were more in this span; these are the newest


class Series(_Strict):
    name: Literal[
        "cpu",
        "memory",
        "copies",
        "requests",
        "errors",
        "latency",
        "storage_free",
        "connections",
        "disk_used",
    ]
    of: str = Field(max_length=64)  # a service, "database", "cache", "site" or "server"
    unit: Unit
    points: list[tuple[AwareDatetime, float]] = Field(max_length=400)


class Metrics(_Strict):
    step_s: int = Field(ge=1)
    series: list[Series] = Field(max_length=100)


class Reading(BaseModel):
    """AWS answers at once. A server is asked the next time it calls, so the answer comes later:
    read it again under its id."""

    state: Literal["DONE", "WAITING", "FAILED"]
    id: UUID | None = None
    logs: Logs | None = None
    metrics: Metrics | None = None
    message: str | None = None
