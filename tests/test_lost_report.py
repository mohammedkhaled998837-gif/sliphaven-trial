"""Berth-days the marina could not sell: closures and suspensions."""

from __future__ import annotations

from datetime import date

from sliphaven.domain.reports.lost import build_lost_report
from sliphaven.periods import DateRange
from sliphaven.store.repositories.closures import ClosureRepository
from sliphaven.store.repositories.suspensions import SuspensionRepository
from tests import factories

JUNE = DateRange(date(2026, 6, 1), date(2026, 7, 1))


def test_a_clean_month_loses_nothing(plain_yard):
    connection, clock, _ = plain_yard
    report = build_lost_report(connection, clock, JUNE)
    assert report.lost.total == 0
    assert report.capacity_days == 30
    assert report.sellable_days == 30


def test_a_berth_closure_loses_its_own_days(plain_yard):
    connection, clock, ids = plain_yard
    ClosureRepository(connection, clock).create(
        period=DateRange(date(2026, 6, 10), date(2026, 6, 14)),
        reason="dredging",
        berth_id=ids["berth"].id,
        actor="ops",
    )
    report = build_lost_report(connection, clock, JUNE)
    assert report.lost.closed == 4
    assert report.lost.suspended == 0


def test_a_dock_closure_loses_a_day_for_every_berth_on_it(plain_yard):
    connection, clock, ids = plain_yard
    second = factories.make_berth(connection, clock, ids["dock"], code="A2")
    assert second.dock_id == ids["dock"].id
    ClosureRepository(connection, clock).create(
        period=DateRange(date(2026, 6, 10), date(2026, 6, 12)),
        reason="storm damage",
        dock_id=ids["dock"].id,
        actor="ops",
    )
    report = build_lost_report(connection, clock, JUNE)
    assert report.lost.closed == 4
    assert report.capacity_days == 60


def test_a_suspension_loses_the_days_the_boat_is_away(plain_yard):
    connection, clock, ids = plain_yard
    contract = factories.make_yard_contract(connection, clock, ids)
    SuspensionRepository(connection, clock).add(
        contract_id=contract.id,
        period=DateRange(date(2026, 6, 20), date(2026, 6, 25)),
        reason="away for repairs",
        actor="ops",
    )
    report = build_lost_report(connection, clock, JUNE)
    assert report.lost.suspended == 5
    assert report.share > 0


def test_only_the_part_inside_the_period_counts(plain_yard):
    connection, clock, ids = plain_yard
    ClosureRepository(connection, clock).create(
        period=DateRange(date(2026, 5, 28), date(2026, 6, 3)),
        reason="dredging",
        berth_id=ids["berth"].id,
        actor="ops",
    )
    report = build_lost_report(connection, clock, JUNE)
    assert report.lost.closed == 2
