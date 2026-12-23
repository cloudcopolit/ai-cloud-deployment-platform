"""When an environment runs. Only arithmetic: no database, no AWS."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.modules.hours.schemas import WorkingHours


def _times(rule: WorkingHours, day: datetime) -> tuple[datetime, datetime]:
    """Start and end on the day of ``day``, in the zone of the rule. A clock that is set forward
    or back that night moves them with it, as it does for the people who work."""
    zone = ZoneInfo(rule.timezone)
    start, end = (
        datetime.combine(day.date(), time.fromisoformat(text), zone)
        for text in (rule.start, rule.end)
    )
    return start, end


def is_open(rule: WorkingHours, now: datetime) -> bool:
    if not rule.on:
        return True
    here = now.astimezone(ZoneInfo(rule.timezone))
    start, end = _times(rule, here)
    return here.isoweekday() in rule.days and start <= here < end


def next_change(rule: WorkingHours, now: datetime) -> datetime | None:
    """When it starts or stops the next time; None when it always runs."""
    if not rule.on:
        return None
    here = now.astimezone(ZoneInfo(rule.timezone))
    for ahead in range(8):  # one day of the week is always chosen
        day = here + timedelta(days=ahead)
        if day.isoweekday() not in rule.days:
            continue
        for at in _times(rule, day):
            if at > here:
                return at
    return None  # pragma: no cover - a week has every day in it


def share_asleep(rule: WorkingHours) -> float:
    """The part of a week in which it does not run."""
    start, end = (time.fromisoformat(text) for text in (rule.start, rule.end))
    hours = (end.hour * 60 + end.minute - start.hour * 60 - start.minute) / 60
    return 1 - hours * len(rule.days) / 168
