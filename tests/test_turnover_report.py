"""How long boats stay, against how long they booked."""

from __future__ import annotations

import sqlite3
from datetime import date

from sliphaven.clock import FixedClock
from sliphaven.domain.reports.turnover import build_turnover_report
from sliphaven.periods import DateRange
from sliphaven.spec.enums import StayStatus
from sliphaven.store.repositories.stays import StayRepository
from tests.scenarios import open_stay

AUGUST = DateRange(date(2026, 8, 1), date(2026, 9, 1))


def _stayed(
    connection: sqlite3.Connection,
    clock: FixedClock,
    stack: dict[str, object],
    arrival: date,
    departure: date,
    left_on: date,
) -> str:
    stay = open_stay(
        connection, clock, stack, period=DateRange(arrival, departure), plan=stack["plan"]
    )
    StayRepository(connection, clock).set_status(stay.id, StayStatus.CHECKED_IN, actor="ops")
    StayRepository(connection, clock).check_out(stay.id, left_on, actor="ops")
    return stay.id


def test_a_stay_that_left_early_counts_as_used_nights_not_booked(plain_yard):
    connection, clock, stack = plain_yard
    _stayed(connection, clock, stack, date(2026, 8, 1), date(2026, 8, 6), date(2026, 8, 4))
    report = build_turnover_report(connection, AUGUST)
    assert report.stays == 1
    assert report.booked_nights == 5
    assert report.used_nights == 3
    assert report.early == 1
    assert report.average_nights == 3


def test_a_stay_that_held_on_is_counted_apart(plain_yard):
    connection, clock, stack = plain_yard
    _stayed(connection, clock, stack, date(2026, 8, 1), date(2026, 8, 4), date(2026, 8, 6))
    report = build_turnover_report(connection, AUGUST)
    assert report.used_nights == 5
    assert report.late == 1
    assert report.early == 0


def test_stays_that_left_outside_the_period_are_left_out(plain_yard):
    connection, clock, stack = plain_yard
    _stayed(connection, clock, stack, date(2026, 7, 1), date(2026, 7, 4), date(2026, 7, 4))
    report = build_turnover_report(connection, AUGUST)
    assert report.stays == 0
    assert report.average_nights == 0


def test_the_average_is_per_class(plain_yard):
    connection, clock, stack = plain_yard
    _stayed(connection, clock, stack, date(2026, 8, 1), date(2026, 8, 4), date(2026, 8, 4))
    _stayed(connection, clock, stack, date(2026, 8, 10), date(2026, 8, 17), date(2026, 8, 17))
    report = build_turnover_report(connection, AUGUST)
    assert len(report.by_class) == 1
    row = report.by_class[0]
    assert row.stays == 2
    assert row.average_nights == 5
