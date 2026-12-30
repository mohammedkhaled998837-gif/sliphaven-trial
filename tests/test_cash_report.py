"""Cash: what came in, what went out, and where the marina stands."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.deposits import take_deposit
from sliphaven.domain.invoicing.posting import void_invoice
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.reports.cash import build_cash_report
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from sliphaven.store.repositories.payments import PaymentRepository
from tests import factories

MAY = month_bounds(2026, 5)


@pytest.fixture()
def billed(connection: sqlite3.Connection, clock: FixedClock):
    stack = factories.make_monthly_yard(connection, clock)
    contract = factories.make_contract(
        connection,
        clock,
        owner=stack["owner"],
        vessel=stack["vessel"],
        berth=stack["berth"],
        plan=stack["plan"],
        period=DateRange(date(2026, 5, 1), date(2026, 11, 1)),
        deposit=Money.parse("500.00"),
    )
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    return (
        connection,
        clock,
        {**stack, "contract": contract, "invoice": run.created[0].invoice_id or ""},
    )


def test_an_empty_ledger_starts_and_ends_at_nothing(connection, clock):
    report = build_cash_report(connection, MAY)
    assert report.opening.is_zero
    assert report.closing.is_zero
    assert report.movement.is_zero


def test_a_payment_is_cash_in(billed):
    connection, clock, ids = billed
    PaymentRepository(connection, clock).record(
        invoice_id=ids["invoice"],
        amount=Money.parse("240.00"),
        method="card",
        received_on=date(2026, 5, 10),
        reference="RCPT-1",
        actor="ops",
    )
    report = build_cash_report(connection, MAY)
    assert report.taken == Money.parse("240.00")
    assert report.closing == Money.parse("240.00")
    assert report.receivable == Money.parse("1000.00")


def test_a_deposit_is_cash_but_not_the_marina_s_money(billed):
    connection, clock, ids = billed
    take_deposit(
        connection,
        clock,
        ids["contract"].id,
        Money.parse("500.00"),
        moved_on=date(2026, 5, 2),
        actor="ops",
    )
    report = build_cash_report(connection, MAY)
    assert report.closing == Money.parse("500.00")
    assert report.held_for_owners == Money.parse("500.00")
    assert report.own_money.is_zero


def test_the_opening_is_what_the_account_held_before(billed):
    connection, clock, ids = billed
    PaymentRepository(connection, clock).record(
        invoice_id=ids["invoice"],
        amount=Money.parse("240.00"),
        method="card",
        received_on=date(2026, 5, 10),
        reference=None,
        actor="ops",
    )
    june = build_cash_report(connection, month_bounds(2026, 6))
    assert june.opening == Money.parse("240.00")
    assert june.taken.is_zero
    assert june.closing == june.opening


def test_a_voided_invoice_never_moves_cash(billed):
    connection, clock, ids = billed
    void_invoice(connection, clock, ids["invoice"], reason="raised in error", actor="ops")
    report = build_cash_report(connection, MAY)
    assert report.taken.is_zero
    assert report.receivable.is_zero
