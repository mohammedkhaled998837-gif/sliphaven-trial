"""One berth on one screen: what holds it, what is booked, what was done."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.maintenance import open_work_order
from sliphaven.domain.reports.berth_view import build_berth_view
from sliphaven.periods import DateRange
from sliphaven.spec.enums import StayStatus
from sliphaven.store.repositories.closures import ClosureRepository
from sliphaven.store.repositories.stays import StayRepository
from tests.scenarios import yard_with_a_boat

TODAY = date(2026, 7, 2)


@pytest.fixture()
def berth_with_a_boat(connection: sqlite3.Connection, clock: FixedClock):
    """A yard with one boat booked onto its berth, ready for the screen."""
    return yard_with_a_boat(connection, clock)


def test_a_boat_that_is_afloat_shows_as_holding_the_berth(berth_with_a_boat):
    connection, clock, ids = berth_with_a_boat
    StayRepository(connection, clock).set_status(ids["stay"].id, StayStatus.CHECKED_IN, actor="ops")
    view = build_berth_view(connection, clock, ids["berth"].id, TODAY)
    assert view.stay is not None
    assert view.occupied
    assert view.next_arrival is None


def test_a_booking_nobody_checked_in_still_holds_the_berth(berth_with_a_boat):
    connection, clock, ids = berth_with_a_boat
    view = build_berth_view(connection, clock, ids["berth"].id, TODAY)
    assert view.stay is None
    assert view.next_arrival is not None
    assert not view.occupied


def test_the_screen_carries_the_closures_and_the_work(berth_with_a_boat):
    connection, clock, ids = berth_with_a_boat
    ClosureRepository(connection, clock).create(
        period=DateRange(date(2026, 6, 1), date(2026, 6, 3)),
        reason="dredging",
        berth_id=ids["berth"].id,
        actor="ops",
    )
    open_work_order(
        connection,
        clock,
        summary="Replace the outer piling",
        opened_on=date(2026, 6, 1),
        actor="ops",
        berth_id=ids["berth"].id,
    )
    view = build_berth_view(connection, clock, ids["berth"].id, TODAY)
    assert [closure.reason for closure in view.closures] == ["dredging"]
    assert [order.summary for order in view.work] == ["Replace the outer piling"]
    assert view.dock is not None
