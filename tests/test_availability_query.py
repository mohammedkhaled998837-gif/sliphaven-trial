"""What is free for a window, and which of those berths a boat would fit."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.availability_query import free_berths
from sliphaven.domain.fit import FitPolicy
from sliphaven.periods import DateRange
from sliphaven.spec.enums import BerthClass
from tests import factories
from tests.scenarios import open_stay

JULY = DateRange(date(2026, 7, 1), date(2026, 7, 5))


@pytest.fixture()
def marina(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_yard(
        connection, clock, berth_class=BerthClass.SMALL, berth_length_mm=9000, berth_beam_mm=3500
    )
    dock = stack["dock"]
    small = stack["berth"]
    large = factories.make_berth(
        connection,
        clock,
        dock,
        code="A2",
        berth_class=BerthClass.LARGE,
        length_mm=16000,
        beam_mm=5200,
    )
    owner, vessel, plan = stack["owner"], stack["vessel"], stack["plan"]
    return (
        connection,
        clock,
        {"small": small, "large": large, "owner": owner, "vessel": vessel, "plan": plan},
    )


def test_every_in_service_berth_is_free_on_an_empty_marina(marina):
    connection, clock, _ = marina
    rows = free_berths(connection, clock, JULY, FitPolicy())
    assert {row.berth.code for row in rows} == {"A1", "A2"}
    assert all(row.fits is None for row in rows)


def test_a_booked_berth_drops_off_the_list(marina):

    connection, clock, yard = marina
    open_stay(
        connection,
        clock,
        yard,
        berth=yard["small"],
        period=DateRange(date(2026, 7, 2), date(2026, 7, 4)),
        plan=yard["plan"],
    )
    rows = free_berths(connection, clock, JULY, FitPolicy())
    assert [row.berth.code for row in rows] == ["A2"]


def test_a_class_filter_narrows_the_list(marina):
    connection, clock, _ = marina
    rows = free_berths(connection, clock, JULY, FitPolicy(), berth_class=BerthClass.SMALL)
    assert [row.berth.code for row in rows] == ["A1"]


def test_a_boat_is_judged_against_each_free_berth(marina):
    connection, clock, yard = marina
    rows = free_berths(connection, clock, JULY, FitPolicy(), vessel=yard["vessel"])
    verdicts = {row.berth.code: row.fits for row in rows}
    assert verdicts == {"A1": False, "A2": True}
    small = next(row for row in rows if row.berth.code == "A1")
    assert "too_long" in small.reason


def test_a_closed_berth_is_never_offered(marina):
    from sliphaven.spec.enums import BerthStatus
    from sliphaven.store.repositories.berths import BerthRepository

    connection, clock, yard = marina
    BerthRepository(connection, clock).set_status(
        yard["small"].id, BerthStatus.OUT_OF_SERVICE, actor="ops"
    )
    rows = free_berths(connection, clock, JULY, FitPolicy())
    assert [row.berth.code for row in rows] == ["A2"]
