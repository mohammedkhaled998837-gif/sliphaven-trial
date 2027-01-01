"""Office clock for real commands, with stable dates and ordered audit stamps."""

from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from time import monotonic

import pytest

from sliphaven.clock import SystemClock

OPENING = datetime(2026, 12, 30, 9, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def desk_day(monkeypatch: pytest.MonkeyPatch) -> Callable[[date], None]:
    start = monotonic()

    def advance(day: date) -> None:
        monkeypatch.setattr(
            __name__ + ".OPENING", OPENING.replace(year=day.year, month=day.month, day=day.day)
        )

    def now(self: SystemClock) -> datetime:
        return OPENING + timedelta(seconds=monotonic() - start)

    monkeypatch.setattr(SystemClock, "now", now)
    return advance
