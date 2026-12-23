"""What the parts of CloudPilot cost and what a month comes to (ADR-071). No database and no clock:
the same days of use and the same prices always give the same invoice."""

from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from cloudpilot_ai.words import counted
from pydantic import BaseModel, ConfigDict, Field, model_validator

LineKind = Literal["PROJECT", "PLACES", "ENVIRONMENT", "AWS_SHARE", "SERVER", "AI_RUNS"]
ZERO = Decimal(0)
SIGNS = {"USD": "$"}


class Step(BaseModel):
    """A part of what a month costs at AWS, and our share of that part."""

    model_config = ConfigDict(extra="forbid")

    up_to_usd: Decimal | None = Field(gt=0)  # None: everything above
    percent: Decimal = Field(ge=0, le=100)


class Prices(BaseModel):
    """One price list. Everything is per month, in the currency of the version; a part of a month
    costs its part, by days."""

    model_config = ConfigDict(extra="forbid")

    project: Decimal = Field(ge=0)
    projects_at_least: int = Field(0, ge=0, le=1000)  # paid for even when fewer are used
    environments_included: int = Field(2, ge=0)  # of each project
    environment: Decimal = Field(ge=0)  # each one more
    server: Decimal = Field(ge=0)
    aws_share: list[Step] = Field(default_factory=list, max_length=6)
    aws_share_limit: Decimal | None = Field(None, gt=0)  # of one environment
    ai_runs_included: int = Field(ge=0)  # for each project, and for a team without any
    ai_run: Decimal = Field(ge=0)  # one more, when the team agreed to pay for more
    usd_rate: Decimal = Field(Decimal(1), gt=0)  # a dollar at AWS in this currency

    @model_validator(mode="after")
    def _steps_go_up(self) -> Prices:
        limits = [step.up_to_usd for step in self.aws_share]
        if limits and (limits[-1] is not None or None in limits[:-1]):
            raise ValueError("Only the last step has no upper end.")
        known = [limit for limit in limits if limit is not None]
        if known != sorted(set(known)):
            raise ValueError("The steps have to go up.")
        return self

    @property
    def is_free(self) -> bool:
        shares = any(step.percent for step in self.aws_share)
        return not (self.project or self.environment or self.server or shares or self.ai_run)


@dataclass(frozen=True)
class Use:
    """A row of ``usage_days``."""

    day: date
    kind: str
    label: str
    quantity: Decimal
    project_id: uuid.UUID | None = None
    environment_id: uuid.UUID | None = None
    server_id: uuid.UUID | None = None
    basis: str | None = None


@dataclass(frozen=True)
class Line:
    kind: LineKind
    text: str
    how: str
    amount: Decimal
    project_id: uuid.UUID | None = None
    project: str | None = None


def cents(amount: Decimal) -> Decimal:
    return amount.quantize(Decimal("0.01"), ROUND_HALF_UP)


def money(amount: Decimal, currency: str = "USD") -> str:
    sign = SIGNS.get(currency)
    return f"{sign}{cents(amount):,}" if sign else f"{currency} {cents(amount):,}"


def share_of(usd: Decimal, steps: list[Step]) -> Decimal:
    """Our share of what a month costs at AWS, in dollars."""
    share, start = ZERO, ZERO
    for step in steps:
        end = usd if step.up_to_usd is None else min(usd, step.up_to_usd)
        if end <= start:
            break
        share += (end - start) * step.percent / 100
        start = end
    return share


def steps_in_words(steps: list[Step]) -> str:
    said: list[str] = []
    start = ZERO
    for step in steps:
        percent = f"{step.percent.normalize():f}%"
        if step.up_to_usd is None:
            said.append(f"{percent} above" if said else percent)
        elif start == ZERO:
            said.append(f"{percent} of the first ${step.up_to_usd:,.0f}")
        else:
            said.append(f"{percent} up to ${step.up_to_usd:,.0f}")
        start = step.up_to_usd or start
    return ", ".join(said)


def runs_included(prices: Prices, projects: int) -> int:
    return prices.ai_runs_included * max(1, projects)


# ───────────────────────── a month ─────────────────────────
@dataclass(frozen=True)
class _Month:
    prices: Prices
    currency: str
    uses: list[Use]
    days: list[date]  # on which these prices counted
    length: int  # days of the calendar month

    def part(self, price: Decimal, days: int) -> Decimal:
        return cents(price * days / self.length)

    def by_days(self, price: Decimal, days: int) -> str:
        said = f"{money(price, self.currency)} a month"
        return said if days == self.length else f"{said}, {days} of {self.length} days"

    @property
    def environments(self) -> list[Use]:
        return [use for use in self.uses if use.kind == "ENVIRONMENT"]


def month_lines(
    prices: Prices,
    currency: str,
    uses: Iterable[Use],
    *,
    days: list[date],
    length: int,
    projects: Mapping[uuid.UUID, str],
    runs_free: int | None = None,
) -> list[Line]:
    """The lines of one invoice for ``days`` under one price list. ``runs_free``: another number of
    runs without a price than the list says, given by staff."""
    counted_days = set(days)
    month = _Month(prices, currency, [u for u in uses if u.day in counted_days], days, length)
    found = [
        *_projects(month, projects),
        *_environments(month, projects),
        *_aws_share(month, projects),
        *_servers(month),
        *_ai_runs(month, runs_free),
    ]
    return [line for line in found if line.amount > 0]


def _projects(month: _Month, names: Mapping[uuid.UUID, str]) -> Iterable[Line]:
    prices = month.prices
    days: dict[uuid.UUID, set[date]] = defaultdict(set)
    for use in month.environments:
        if use.project_id is not None:
            days[use.project_id].add(use.day)
    for project_id, seen in sorted(days.items(), key=lambda item: names.get(item[0], "")):
        name = names.get(project_id, "a project")
        yield Line(
            "PROJECT",
            f"Project {name}",
            month.by_days(prices.project, len(seen)),
            month.part(prices.project, len(seen)),
            project_id,
            name,
        )
    if prices.projects_at_least:
        missing = sum(
            max(0, prices.projects_at_least - sum(day in seen for seen in days.values()))
            for day in month.days
        )
        yield Line(
            "PLACES",
            f"Projects up to the {prices.projects_at_least} this plan starts with",
            f"{month.by_days(prices.project, missing)} of places without a project"
            if missing != month.length
            else f"{money(prices.project, month.currency)} a month, one place without a project",
            month.part(prices.project, missing),
        )


def _environments(month: _Month, names: Mapping[uuid.UUID, str]) -> Iterable[Line]:
    prices = month.prices
    a_day: dict[uuid.UUID, dict[date, int]] = defaultdict(lambda: defaultdict(int))
    for use in month.environments:
        if use.project_id is not None:
            a_day[use.project_id][use.day] += 1
    for project_id, by_day in sorted(a_day.items(), key=lambda item: names.get(item[0], "")):
        more = sum(max(0, n - prices.environments_included) for n in by_day.values())
        name = names.get(project_id, "a project")
        most = max(by_day.values()) - prices.environments_included
        days = f"{counted(most, 'environment')} more, {more} days in all"
        yield Line(
            "ENVIRONMENT",
            f"Environments of {name} beyond {prices.environments_included}",
            month.by_days(prices.environment, more)
            if most <= 1
            else f"{money(prices.environment, month.currency)} a month each: {days}",
            month.part(prices.environment, more),
            project_id,
            name,
        )


def _aws_share(month: _Month, names: Mapping[uuid.UUID, str]) -> Iterable[Line]:
    prices = month.prices
    cost: dict[uuid.UUID, Decimal] = defaultdict(lambda: ZERO)
    newest: dict[uuid.UUID, Use] = {}
    measured: dict[uuid.UUID, set[str | None]] = defaultdict(set)
    for use in sorted(month.environments, key=lambda one: one.day):
        if use.environment_id is not None and use.quantity > 0:
            cost[use.environment_id] += use.quantity
            newest[use.environment_id] = use
            measured[use.environment_id].add(use.basis)
    total = sum(cost.values(), ZERO)
    whole = share_of(total, prices.aws_share)
    for environment_id, usd in sorted(cost.items(), key=lambda item: newest[item[0]].label):
        use = newest[environment_id]
        amount = cents(whole * usd / total * prices.usd_rate)
        first = prices.aws_share[0] if prices.aws_share else None
        in_first = first is not None and (first.up_to_usd is None or total <= first.up_to_usd)
        said = f"{first.percent.normalize():f}%" if first and in_first else None
        how = f"{said} of" if said else f"{steps_in_words(prices.aws_share)}, of"
        how += f" ${cents(usd):,}"
        if measured[environment_id] == {"aws"}:
            how += ", as AWS counted it"
        elif measured[environment_id] == {"plan"}:
            how += ", as its plan estimated it"
        else:
            how += ", in part as its plan estimated it"
        if not said and len(cost) > 1:
            how += f"; the steps count for the ${cents(total):,} of all environments"
        limit = prices.aws_share_limit
        if limit is not None and amount > limit:
            amount = cents(limit)
            how += f"; never more than {money(limit, month.currency)}"
        project = names.get(use.project_id) if use.project_id else None
        yield Line(
            "AWS_SHARE",
            f"Looking after {use.label} at AWS",
            how,
            amount,
            use.project_id,
            project,
        )


def _servers(month: _Month) -> Iterable[Line]:
    days: dict[uuid.UUID, int] = defaultdict(int)
    names: dict[uuid.UUID, str] = {}
    for use in month.uses:
        if use.kind == "SERVER" and use.server_id is not None:
            days[use.server_id] += 1
            names[use.server_id] = use.label
    for server_id, count in sorted(days.items(), key=lambda item: names[item[0]]):
        yield Line(
            "SERVER",
            f"Server {names[server_id]}",
            month.by_days(month.prices.server, count),
            month.part(month.prices.server, count),
        )


def _ai_runs(month: _Month, runs_free: int | None) -> Iterable[Line]:
    prices = month.prices
    runs = int(sum((use.quantity for use in month.uses if use.kind == "AI_RUNS"), ZERO))
    free = runs_free if runs_free is not None else runs_included(prices, most_projects(month.uses))
    if runs > free:
        yield Line(
            "AI_RUNS",
            f"{counted(runs - free, 'analysis', 'analyses')} with AI beyond the {free} of the plan",
            f"{money(prices.ai_run, month.currency)} each",
            cents(prices.ai_run * (runs - free)),
        )


def most_projects(uses: Iterable[Use]) -> int:
    """How many projects were looked after on the day with the most of them."""
    by_day: dict[date, set[uuid.UUID]] = defaultdict(set)
    for use in uses:
        if use.kind == "ENVIRONMENT" and use.project_id is not None:
            by_day[use.day].add(use.project_id)
    return max((len(found) for found in by_day.values()), default=0)
