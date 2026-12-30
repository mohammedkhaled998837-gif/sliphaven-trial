"""The half-open date range convention and everything derived from it."""

from __future__ import annotations

from datetime import date

import pytest

from sliphaven.errors import ValidationError
from sliphaven.periods import (
    DateRange,
    days_in_month,
    month_bounds,
    parse_date,
    season_bounds,
)


def test_parse_date_is_strict_iso() -> None:
    assert parse_date("2026-05-01") == date(2026, 5, 1)
    for bad in ["2026-5-1", "01/05/2026", "2026-02-30", "", "2026-05-01T00:00:00"]:
        with pytest.raises(ValidationError):
            parse_date(bad)


def test_range_rejects_reversed_bounds() -> None:
    with pytest.raises(ValidationError):
        DateRange(date(2026, 5, 2), date(2026, 5, 1))


def test_nights_are_days_between_arrival_and_departure() -> None:
    stay = DateRange(date(2026, 5, 1), date(2026, 5, 4))
    assert stay.nights == 3
    assert stay.days == 3


def test_overlap_is_half_open() -> None:
    first = DateRange(date(2026, 5, 1), date(2026, 5, 4))
    handover = DateRange(date(2026, 5, 4), date(2026, 5, 6))
    same_day = DateRange(date(2026, 5, 3), date(2026, 5, 5))
    assert not first.overlaps(handover)
    assert first.overlaps(same_day)
    assert first.overlap_days(same_day) == 1


def test_zero_length_range_never_overlaps() -> None:
    point = DateRange(date(2026, 5, 3), date(2026, 5, 3))
    stay = DateRange(date(2026, 5, 1), date(2026, 5, 5))
    assert not point.overlaps(stay)
    assert point.intersection(stay) is None


def test_intersection_and_containment() -> None:
    wide = DateRange(date(2026, 5, 1), date(2026, 6, 1))
    inner = DateRange(date(2026, 5, 10), date(2026, 5, 20))
    assert wide.covers(inner)
    assert not inner.covers(wide)
    assert wide.intersection(inner) == inner
    assert wide.contains(date(2026, 5, 10))
    assert not wide.contains(date(2026, 6, 1))


def test_shift_moves_both_bounds() -> None:
    moved = DateRange(date(2026, 5, 1), date(2026, 5, 4)).shift(10)
    assert moved == DateRange(date(2026, 5, 11), date(2026, 5, 14))


def test_month_bounds_handles_december() -> None:
    assert month_bounds(2026, 12) == DateRange(date(2026, 12, 1), date(2027, 1, 1))
    assert days_in_month(2024, 2) == 29
    assert days_in_month(2026, 2) == 28
    with pytest.raises(ValidationError):
        month_bounds(2026, 13)


def test_seasons_split_the_year_at_the_start_of_may_and_november() -> None:
    assert season_bounds(date(2026, 5, 1))[0] == "summer"
    assert season_bounds(date(2026, 10, 31))[0] == "summer"
    assert season_bounds(date(2026, 11, 1))[0] == "winter"
    name, bounds = season_bounds(date(2026, 1, 15))
    assert name == "winter"
    assert bounds == DateRange(date(2025, 11, 1), date(2026, 5, 1))
