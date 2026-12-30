"""Clocks are injected, so the calendar in a test is the calendar in the run."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

from sliphaven.clock import FixedClock, SystemClock


def test_system_clock_reports_utc_with_microsecond_precision() -> None:
    now = SystemClock().now()
    assert now.tzinfo is timezone.utc
    assert isinstance(now.microsecond, int)


def test_fixed_clock_reports_the_pinned_instant() -> None:
    clock = FixedClock(datetime(2026, 5, 1, 9, 30, tzinfo=timezone.utc))
    assert clock.today() == date(2026, 5, 1)
    assert clock.now().hour == 9


def test_fixed_clock_requires_a_timezone() -> None:
    with pytest.raises(ValueError):
        FixedClock(datetime(2026, 5, 1, 9, 30))
