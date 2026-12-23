"""The time, for everything about money: one place, so that a test can let months go by."""

from __future__ import annotations

from datetime import UTC, date, datetime


def now() -> datetime:
    return datetime.now(UTC)


def today() -> date:
    """Days of use and months are counted in UTC."""
    return now().date()
