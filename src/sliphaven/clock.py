"""Time as an injected dependency.

Nothing in the domain calls ``date.today()``. The CLI builds a clock once and
passes it down, so a billing run can be replayed for any date and a test can
pin the calendar without freezing the process.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Protocol


class Clock(Protocol):
    """The two readings Sliphaven needs from the outside world."""

    def today(self) -> date: ...

    def now(self) -> datetime: ...


@dataclass(frozen=True, slots=True)
class SystemClock:
    """The wall clock, always in UTC so stored timestamps sort."""

    def today(self) -> date:
        return self.now().date()

    def now(self) -> datetime:
        # Microseconds are kept: the audit trail orders events that happen in
        # the same second, and a truncated timestamp would lose that order.
        return datetime.now(tz=timezone.utc)


@dataclass(frozen=True, slots=True)
class FixedClock:
    """A clock pinned to one instant, for tests and for replays."""

    instant: datetime = field(default_factory=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc))

    def __post_init__(self) -> None:
        if self.instant.tzinfo is None:
            raise ValueError("a fixed clock needs a timezone-aware instant")

    def today(self) -> date:
        return self.instant.date()

    def now(self) -> datetime:
        return self.instant
