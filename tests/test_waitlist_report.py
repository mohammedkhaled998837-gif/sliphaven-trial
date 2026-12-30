"""Demand for berths: the queue read next to what can still be sold."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.fit import FitPolicy
from sliphaven.domain.reports.waitlist import build_waitlist_report
from sliphaven.periods import DateRange
from sliphaven.spec.enums import BerthClass, WaitlistStatus
from sliphaven.store.repositories.waitlist import WaitlistRepository
from tests import factories

TODAY = date(2026, 6, 1)


@pytest.fixture()
def queue(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_yard(connection, clock)
    entries = WaitlistRepository(connection, clock)
    first = entries.add(
        vessel_id=stack["vessel"].id,
        owner_id=stack["owner"].id,
        berth_class=BerthClass.MEDIUM,
        min_length_mm=0,
        requested_from=date(2026, 5, 1),
        priority=0,
        actor="ops",
    )
    second = entries.add(
        vessel_id=stack["vessel"].id,
        owner_id=stack["owner"].id,
        berth_class=BerthClass.MEDIUM,
        min_length_mm=0,
        requested_from=date(2026, 5, 20),
        priority=2,
        actor="ops",
    )
    return connection, clock, {**stack, "first": first, "second": second}


def test_the_queue_is_counted_per_class(queue):
    connection, clock, _ = queue
    report = build_waitlist_report(connection, clock, TODAY, FitPolicy())
    medium = next(row for row in report.by_class if row.berth_class is BerthClass.MEDIUM)
    assert medium.waiting == 2
    assert report.waiting == 2


def test_the_longest_wait_is_the_oldest_request(queue):
    connection, clock, _ = queue
    report = build_waitlist_report(connection, clock, TODAY, FitPolicy())
    medium = next(row for row in report.by_class if row.berth_class is BerthClass.MEDIUM)
    assert medium.longest_wait_days == 31


def test_an_offer_in_hand_is_counted_apart(queue):
    connection, clock, ids = queue
    WaitlistRepository(connection, clock).set_status(
        ids["second"].id, WaitlistStatus.OFFERED, actor="ops"
    )
    report = build_waitlist_report(connection, clock, TODAY, FitPolicy())
    medium = next(row for row in report.by_class if row.berth_class is BerthClass.MEDIUM)
    assert medium.waiting == 1
    assert medium.offered == 1
    assert report.offered == 1


def test_a_class_with_nothing_free_has_no_pressure_figure(queue):
    connection, clock, ids = queue
    factories.make_yard_contract(
        connection,
        clock,
        ids,
        period=DateRange(date(2026, 5, 1), date(2026, 11, 1)),
    )
    report = build_waitlist_report(connection, clock, TODAY, FitPolicy())
    medium = next(row for row in report.by_class if row.berth_class is BerthClass.MEDIUM)
    assert medium.free_berths == 0
    assert medium.pressure is None
    assert report.tightest is not None
    assert report.tightest.berth_class is BerthClass.MEDIUM
