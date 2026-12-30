"""Electricity: what the meters read, and what the invoices charged for it."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.reports.power import build_power_report
from sliphaven.periods import DateRange
from sliphaven.store.repositories.meters import MeterRepository
from tests import factories

MAY = DateRange(date(2026, 5, 1), date(2026, 6, 1))


@pytest.fixture()
def metered(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_yard(
        connection, clock, plan_code="MED-MONTH", plan_unit=factories.RateUnit.MONTH
    )
    contract = factories.make_yard_contract(connection, clock, stack)
    MeterRepository(connection, clock).record(
        berth_id=stack["berth"].id,
        contract_id=contract.id,
        read_on=date(2026, 5, 10),
        kwh_milli=120_000,
        actor="ops",
    )
    return connection, clock, {**stack, "contract": contract}


def test_the_meters_are_read_per_berth(metered):
    connection, _, ids = metered
    report = build_power_report(connection, MAY)
    assert [(entry.berth_code, entry.kwh_milli) for entry in report.by_berth] == [
        (ids["berth"].code, 120_000)
    ]
    assert report.metered_kwh_milli == 120_000


def test_nothing_is_billed_until_an_invoice_carries_it(metered):
    connection, _, _unused = metered
    report = build_power_report(connection, MAY)
    assert report.billed_kwh_milli == 0
    assert report.revenue.is_zero
    assert report.included_kwh_milli == 120_000
    assert report.average_cents_per_kwh is None


def test_a_reading_outside_the_period_is_left_out(metered):
    connection, _, _unused = metered
    report = build_power_report(connection, DateRange(date(2026, 7, 1), date(2026, 8, 1)))
    assert report.metered_kwh_milli == 0
    assert report.by_berth == ()


def test_a_corrected_reading_is_named_in_the_power_report(
    connection: sqlite3.Connection, clock: FixedClock, plain_yard
) -> None:
    """The report says how much of what it shows came from a figure somebody changed."""
    from datetime import date

    from tests.factories import make_yard_contract

    _connection, _clock, yard = plain_yard
    contract = make_yard_contract(connection, clock, yard)
    readings = MeterRepository(connection, clock)
    reading = readings.record(
        berth_id=yard["berth"].id,
        read_on=date(2026, 5, 10),
        kwh_milli=60_000,
        contract_id=contract.id,
        actor="ops",
    )
    readings.correct(
        reading.id,
        kwh_milli=54_000,
        reason="a digit was keyed out",
        on=date(2026, 5, 12),
        actor="ops",
    )
    found = build_power_report(connection, MAY)
    assert found.metered_kwh_milli == 54_000
    assert found.corrected_kwh_milli == -6_000
    assert [entry.berth_code for entry in found.corrected_berths] == ["A1"]
