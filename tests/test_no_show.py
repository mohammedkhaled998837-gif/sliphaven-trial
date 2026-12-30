"""A booking nobody turned up for: one night charged, the berth released."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.availability_query import free_berths
from sliphaven.domain.fit import FitPolicy
from sliphaven.domain.no_show import mark_no_show
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.periods import DateRange
from sliphaven.spec.enums import StayStatus
from sliphaven.store.repositories.stays import StayRepository
from tests import factories
from tests.scenarios import open_stay

BOOKING = DateRange(date(2026, 7, 1), date(2026, 7, 4))


@pytest.fixture()
def booked(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_yard(connection, clock, plan_amount="180.00")
    stay = open_stay(connection, clock, stack, period=BOOKING, plan=stack["plan"])
    return connection, clock, {**stack, "stay": stay}


def test_the_first_night_is_charged_and_the_booking_cancelled(booked):
    connection, clock, ids = booked
    record = mark_no_show(connection, clock, ids["stay"].id, on=date(2026, 7, 1), actor="ops")
    assert record.stay.status is StayStatus.CANCELLED
    assert record.charged.cents == 18000
    assert record.invoice.total.cents == 18000
    assert record.invoice.status.value == "issued"


def test_the_berth_goes_back_on_the_market(booked):
    connection, clock, ids = booked
    assert free_berths(connection, clock, BOOKING, FitPolicy()) == []
    mark_no_show(connection, clock, ids["stay"].id, on=date(2026, 7, 2), actor="ops")
    assert [row.berth.code for row in free_berths(connection, clock, BOOKING, FitPolicy())] == [
        ids["berth"].code
    ]


def test_a_boat_that_arrived_cannot_be_a_no_show(booked):
    connection, clock, ids = booked
    StayRepository(connection, clock).set_status(ids["stay"].id, StayStatus.CHECKED_IN, actor="ops")
    with pytest.raises(RuleViolation, match="never checked in"):
        mark_no_show(connection, clock, ids["stay"].id, on=date(2026, 7, 1), actor="ops")


def test_a_no_show_cannot_be_dated_before_the_boat_was_due(booked):
    connection, clock, ids = booked
    with pytest.raises(ValidationError, match="before the boat was due"):
        mark_no_show(connection, clock, ids["stay"].id, on=date(2026, 6, 30), actor="ops")


def test_the_same_booking_cannot_be_charged_twice(booked):
    connection, clock, ids = booked
    mark_no_show(connection, clock, ids["stay"].id, on=date(2026, 7, 1), actor="ops")
    with pytest.raises(RuleViolation, match="never checked in"):
        mark_no_show(connection, clock, ids["stay"].id, on=date(2026, 7, 1), actor="ops")
