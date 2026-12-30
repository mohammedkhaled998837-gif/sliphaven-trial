"""The forecast: booked berth-days against the berths that can be sold."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.reports.forecast import build_forecast
from sliphaven.periods import DateRange
from sliphaven.spec.enums import BerthClass
from tests import factories

JULY = DateRange(date(2026, 7, 1), date(2026, 7, 15))


@pytest.fixture()
def one_berth(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_yard(
        connection, clock, plan_code="MED-MONTH", plan_unit=factories.RateUnit.MONTH
    )
    return connection, clock, stack


def test_an_empty_marina_is_forecast_at_nothing(one_berth):
    connection, clock, _ = one_berth
    forecast = build_forecast(connection, clock, JULY)
    assert [week.occupied_days for week in forecast.weeks] == [0, 0]
    assert forecast.utilisation == 0


def test_a_booking_fills_the_weeks_it_covers(one_berth):
    connection, clock, ids = one_berth
    factories.make_yard_contract(
        connection,
        clock,
        ids,
        period=DateRange(date(2026, 7, 1), date(2026, 8, 1)),
    )
    forecast = build_forecast(connection, clock, JULY)
    assert [week.occupied_days for week in forecast.weeks] == [7, 7]
    assert [week.free_days for week in forecast.weeks] == [0, 0]
    assert forecast.utilisation == 1


def test_the_forecast_counts_only_the_berths_that_can_be_sold(one_berth):
    connection, clock, _ = one_berth
    forecast = build_forecast(connection, clock, JULY)
    # One sellable berth over two weeks.
    assert forecast.capacity_days == 14
    assert forecast.by_class[BerthClass.MEDIUM] == (0, 14)


def test_the_busiest_week_is_the_one_with_the_most_booked(one_berth):
    connection, clock, ids = one_berth
    factories.make_yard_contract(
        connection,
        clock,
        ids,
        period=DateRange(date(2026, 7, 8), date(2026, 7, 15)),
    )
    forecast = build_forecast(connection, clock, JULY)
    assert forecast.busiest is not None
    assert forecast.busiest.period.start == date(2026, 7, 8)


def test_a_window_shorter_than_a_week_is_one_short_week(one_berth):
    connection, clock, _ = one_berth
    forecast = build_forecast(connection, clock, DateRange(date(2026, 7, 1), date(2026, 7, 4)))
    assert len(forecast.weeks) == 1
    assert forecast.weeks[0].capacity_days == 3
