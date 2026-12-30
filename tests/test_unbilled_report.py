"""Billing that has not happened: the check before a month is closed."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.reports.unbilled import build_unbilled_report
from sliphaven.periods import DateRange
from sliphaven.spec.enums import StayStatus
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.stays import StayRepository
from tests import factories
from tests.scenarios import open_stay, yard_with_a_contract

JUNE = DateRange(date(2026, 6, 1), date(2026, 7, 1))


@pytest.fixture()
def running(connection: sqlite3.Connection, clock: FixedClock):
    """A yard with one boat booked onto its berth, ready for the screen."""
    return yard_with_a_contract(connection, clock)


def test_a_running_contract_with_no_invoice_is_named(running):
    connection, _, ids = running
    report = build_unbilled_report(connection, JUNE)
    assert [row.subject_id for row in report.rows] == [ids["contract"].id]
    assert report.contracts == 1
    assert report.rows[0].berth_code == ids["berth"].code


@pytest.mark.parametrize(
    ("issued", "still_unbilled"),
    [(True, 0), (False, 1)],
    ids=["issued invoice clears it", "draft invoice does not"],
)
def test_only_an_issued_invoice_clears_the_month(running, issued, still_unbilled):
    connection, clock, ids = running
    InvoiceRepository(connection, clock).create(
        subject_kind="contract",
        subject_id=ids["contract"].id,
        period=JUNE,
        lines=[factories.charge_line()],
        issue=issued,
        actor="ops",
    )
    assert build_unbilled_report(connection, JUNE).count == still_unbilled


def test_a_stay_that_left_without_a_bill_is_named(running):
    connection, clock, ids = running
    stay = open_stay(
        connection,
        clock,
        ids,
        period=DateRange(date(2026, 6, 10), date(2026, 6, 13)),
        plan=ids["plan"],
    )
    StayRepository(connection, clock).set_status(stay.id, StayStatus.CHECKED_IN, actor="ops")
    StayRepository(connection, clock).check_out(stay.id, date(2026, 6, 13), actor="ops")
    report = build_unbilled_report(connection, JUNE)
    assert report.stays == 1
    assert stay.id in {row.subject_id for row in report.rows}


def test_a_month_with_nothing_running_is_clear(running):
    connection, _, _ = running
    report = build_unbilled_report(connection, DateRange(date(2027, 1, 1), date(2027, 2, 1)))
    assert report.count == 0
