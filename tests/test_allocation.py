"""One payment spread over the invoices an owner still owes."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.allocation import allocate_payment
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.store.repositories.invoices import InvoiceRepository
from tests import factories

MAY = DateRange(date(2026, 5, 1), date(2026, 6, 1))
JUNE = DateRange(date(2026, 6, 1), date(2026, 7, 1))


@pytest.fixture()
def billed(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    """The shared owner, with an invoice for May and another for June."""
    bill_contracts(connection, clock, period=MAY, actor="ops")
    bill_contracts(connection, clock, period=JUNE, actor="ops")
    return connection, clock, billed_owner["owner"]


def test_a_payment_clears_the_oldest_invoice_first(billed):
    connection, clock, owner = billed
    result = allocate_payment(
        connection,
        clock,
        owner.id,
        Money.parse("1300.00"),
        received_on=date(2026, 6, 15),
        method="transfer",
        reference="BGC-1",
        actor="ops",
    )
    assert [(item.number, item.amount) for item in result.allocations] == [
        ("INV-2026-0001", Money.parse("1240.00")),
        ("INV-2026-0002", Money.parse("60.00")),
    ]
    assert result.applied == Money.parse("1300.00")
    invoices = InvoiceRepository(connection, clock).list_all()
    assert invoices[0].outstanding.is_zero
    assert invoices[1].outstanding == Money.parse("1180.00")


def test_an_amount_beyond_what_is_owed_is_refused(billed):
    connection, clock, owner = billed
    with pytest.raises(RuleViolation) as caught:
        allocate_payment(
            connection,
            clock,
            owner.id,
            Money.parse("5000.00"),
            received_on=date(2026, 6, 15),
            method="transfer",
            reference=None,
            actor="ops",
        )
    assert caught.value.details["owes"] == "2480.00"
    assert InvoiceRepository(connection, clock).list_all()[0].paid.is_zero


def test_a_dry_run_reports_the_split_and_writes_nothing(billed):
    connection, clock, owner = billed
    before = connection.execute("SELECT count(*) FROM payments").fetchone()[0]
    result = allocate_payment(
        connection,
        clock,
        owner.id,
        Money.parse("2480.00"),
        received_on=date(2026, 6, 15),
        method="transfer",
        reference=None,
        actor="ops",
        dry_run=True,
    )
    assert len(result.allocations) == 2
    assert connection.execute("SELECT count(*) FROM payments").fetchone()[0] == before


def test_an_owner_with_nothing_outstanding_is_refused(
    connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict
):
    owner = factories.make_owner(connection, clock)
    with pytest.raises(RuleViolation):
        allocate_payment(
            connection,
            clock,
            owner.id,
            Money.parse("10.00"),
            received_on=date(2026, 6, 15),
            method="transfer",
            reference=None,
            actor="ops",
        )


@pytest.mark.parametrize("amount", ["0.00", "-1.00"])
def test_the_amount_has_to_be_positive(billed, amount: str):
    connection, clock, owner = billed
    with pytest.raises(ValidationError):
        allocate_payment(
            connection,
            clock,
            owner.id,
            Money.parse(amount),
            received_on=date(2026, 6, 15),
            method="transfer",
            reference=None,
            actor="ops",
        )
