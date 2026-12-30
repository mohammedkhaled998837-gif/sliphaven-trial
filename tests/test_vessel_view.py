"""One boat on one screen: measurements, owner, where it is, where it has been."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.reports.vessel_view import build_vessel_view
from sliphaven.spec.enums import StayStatus
from sliphaven.store.repositories.stays import StayRepository
from tests.scenarios import yard_with_a_boat

TODAY = date(2026, 7, 2)


@pytest.fixture()
def boat(connection: sqlite3.Connection, clock: FixedClock):
    """A yard with one boat booked onto its berth, ready for the screen."""
    return yard_with_a_boat(connection, clock)


def test_the_screen_carries_the_owner_and_the_measurements(boat):
    connection, clock, ids = boat
    view = build_vessel_view(connection, clock, ids["vessel"].id, TODAY)
    assert view.owner.id == ids["owner"].id
    assert view.vessel.loa_mm == ids["vessel"].loa_mm


def test_a_boat_afloat_shows_the_stay_it_is_on(boat):
    connection, clock, ids = boat
    StayRepository(connection, clock).set_status(ids["stay"].id, StayStatus.CHECKED_IN, actor="ops")
    view = build_vessel_view(connection, clock, ids["vessel"].id, TODAY)
    assert view.stay is not None
    assert view.stay.id == ids["stay"].id
    assert view.recent_stays[0].id == ids["stay"].id


def test_a_boat_between_trips_has_no_stay(boat):
    connection, clock, ids = boat
    view = build_vessel_view(connection, clock, ids["vessel"].id, date(2026, 8, 1))
    assert view.stay is None
    assert view.contract is None
    assert view.recent_stays[0].id == ids["stay"].id
