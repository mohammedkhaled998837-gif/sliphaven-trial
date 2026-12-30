"""Invoices past the day they were due, worked oldest debt first."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.reports.overdue import overdue_invoices
from sliphaven.money import Money
from sliphaven.periods import DateRange
from tests.scenarios import open_stay

MAY = DateRange(date(2026, 5, 1), date(2026, 6, 1))


@pytest.fixture()
def billed(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    """The shared owner, with one invoice raised for May."""
    bill_contracts(connection, clock, period=MAY, actor="ops")
    return connection, clock, billed_owner["owner"]


def test_an_invoice_inside_the_grace_period_is_not_overdue(billed):
    connection, _, _ = billed
    assert overdue_invoices(connection, today=date(2026, 5, 10), grace_days=30) == []


def test_a_late_invoice_is_reported_with_its_days_late(billed):
    connection, _, owner = billed
    rows = overdue_invoices(connection, today=date(2026, 6, 15), grace_days=30)
    assert len(rows) == 1
    assert rows[0].owner_name == owner.name
    assert rows[0].due_on == date(2026, 5, 31)
    assert rows[0].days_late == 15
    assert rows[0].outstanding == Money.parse("1240.00")


def test_a_settled_invoice_drops_off_the_list(billed):
    connection, clock, owner = billed
    from sliphaven.domain.allocation import allocate_payment

    allocate_payment(
        connection,
        clock,
        owner.id,
        Money.parse("1240.00"),
        received_on=date(2026, 5, 20),
        method="transfer",
        reference=None,
        actor="ops",
    )
    assert overdue_invoices(connection, today=date(2026, 6, 15), grace_days=30) == []


def test_both_invoices_are_listed_when_both_are_late(billed):
    connection, clock, _ = billed
    bill_contracts(
        connection, clock, period=DateRange(date(2026, 6, 1), date(2026, 7, 1)), actor="ops"
    )
    rows = overdue_invoices(connection, today=date(2026, 8, 1), grace_days=30)
    # Both were issued on the clock's day, so they are equally late and the order
    # falls back to the invoice number.
    assert [row.number for row in rows] == ["INV-2026-0001", "INV-2026-0002"]
    assert {row.days_late for row in rows} == {62}


def test_a_transient_guests_invoice_is_chased_too(
    connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict
):
    """A stay is billed to its own owner, so its invoice has to be chased too."""
    from sliphaven.domain.invoicing.stay_close import close_stay
    from sliphaven.spec.enums import StayStatus
    from sliphaven.store.repositories.settings import GRACE_DAYS, SettingsRepository
    from sliphaven.store.repositories.stays import StayRepository
    from tests import factories

    plan = factories.make_plan(connection, clock, code="MED-NIGHT")
    stay = open_stay(
        connection,
        clock,
        billed_owner,
        period=DateRange(date(2026, 5, 1), date(2026, 5, 4)),
        plan=plan,
    )
    StayRepository(connection, clock).set_status(stay.id, StayStatus.CHECKED_IN, actor="ops")
    marina = connection.execute("SELECT id FROM marinas").fetchone()["id"]
    SettingsRepository(connection, clock).set_int(marina, GRACE_DAYS, 0, actor="ops")
    close_stay(
        connection,
        clock,
        marina_id=marina,
        stay_id=stay.id,
        checked_out_on=date(2026, 5, 4),
        actor="ops",
    )
    rows = overdue_invoices(connection, today=date(2026, 6, 1), grace_days=0)
    assert [row.number for row in rows] == ["INV-2026-0001"]
    assert rows[0].owner_name == billed_owner["owner"].name


def test_a_late_fee_appears_on_the_owner_account_inside_the_bill() -> None:
    """The fee line names the days, the rate and the money, without double counting it."""
    from sliphaven.domain.reports.statement import AccountFee, build_account_statement
    from sliphaven.money import Money

    statement = build_account_statement(
        owner_id="own_1",
        owner_name="A. Fisher",
        invoices=[],
        payments=[],
        refunds=[],
        credits=[],
        start=date(2026, 5, 1),
        end=date(2026, 5, 31),
        fees=[
            AccountFee(
                on=date(2026, 5, 20),
                invoice_number="INV-2026-0001",
                days_late=12,
                rate_bps=1800,
                amount=Money.parse("42.00"),
            )
        ],
    )
    assert len(statement.entries) == 1
    entry = statement.entries[0]
    assert "12 day(s) late" in entry.description
    assert "42.00 charged" in entry.description
    assert entry.charge.is_zero and entry.settled.is_zero
    assert statement.closing.is_zero


def test_only_money_that_arrived_by_the_day_reduces_what_was_owed() -> None:
    """Ageing at a past day must ignore a payment that came after it."""
    from sliphaven.domain.reports.aging import settled_by_invoice
    from sliphaven.spec.entities import CreditNote, Payment

    payments = [
        Payment(
            id="pay_1",
            invoice_id="inv_1",
            amount=Money.parse("100.00"),
            method="cash",
            received_on=date(2026, 5, 3),
            reference=None,
            created_at="2026-05-03T08:00:00+00:00",
        ),
        Payment(
            id="pay_2",
            invoice_id="inv_1",
            amount=Money.parse("50.00"),
            method="cash",
            received_on=date(2026, 6, 3),
            reference=None,
            created_at="2026-06-03T08:00:00+00:00",
        ),
    ]
    credits = [
        CreditNote(
            id="crn_1",
            invoice_id="inv_1",
            number="CRN-1",
            amount=Money.parse("25.00"),
            reason="goodwill",
            issued_on=date(2026, 5, 4),
            created_at="2026-05-04T08:00:00+00:00",
        )
    ]
    settled = settled_by_invoice(payments, credits, date(2026, 5, 31))
    assert settled == {"inv_1": Money.parse("125.00")}
