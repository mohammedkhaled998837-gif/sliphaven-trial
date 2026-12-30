"""The owner statement, read straight off the report rather than through the command.

The statement is what the office hands an owner who asks what they are paying for, so its window and
its running balance are the two things that have to be right. The command tests cover the sheet it
prints; these cover the assembly, which is where a payment lands on the wrong day.
"""

from __future__ import annotations

from datetime import date

import pytest

from sliphaven.domain.reports.statement import (
    DepositMovement,
    StatementFee,
    build_statement,
)
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Invoice, Payment
from sliphaven.spec.enums import InvoiceStatus


def _invoice(number: str, issued: date, total_cents: int) -> Invoice:
    return Invoice(
        id=f"inv-{number}",
        number=number,
        subject_kind="contract",
        subject_id="con-1",
        period=DateRange(issued, issued),
        status=InvoiceStatus.ISSUED,
        issued_on=issued,
        total=Money(total_cents),
        paid=Money.zero(),
        credited=Money.zero(),
        created_at=issued.isoformat(),
    )


def _payment(number: str, received: date, cents: int) -> Payment:
    return Payment(
        id=f"pay-{number}",
        invoice_id=f"inv-{number}",
        amount=Money(cents),
        method="card",
        received_on=received,
        reference=None,
        created_at=received.isoformat(),
    )


def test_the_window_is_dated_by_the_transaction_not_the_period() -> None:
    invoices = [_invoice("A1", date(2026, 5, 3), 12_000), _invoice("B1", date(2026, 6, 3), 9_000)]
    found = build_statement("own-1", invoices, [], start=date(2026, 5, 1), end=date(2026, 6, 1))
    assert [entry.reference for entry in found.entries] == ["A1"]
    assert found.charged == Money(12_000)


def test_a_payment_lands_on_the_day_it_came_in() -> None:
    invoices = [_invoice("A1", date(2026, 5, 3), 12_000)]
    payments = [_payment("A1", date(2026, 5, 20), 5_000)]
    found = build_statement(
        "own-1", invoices, payments, start=date(2026, 5, 1), end=date(2026, 6, 1)
    )
    assert found.paid == Money(5_000)
    assert found.balance == Money(7_000)
    assert [entry.on for entry in found.entries] == [date(2026, 5, 3), date(2026, 5, 20)]


def test_the_running_balance_follows_the_entries() -> None:
    invoices = [_invoice("A1", date(2026, 5, 3), 10_000)]
    payments = [_payment("A1", date(2026, 5, 4), 4_000)]
    found = build_statement(
        "own-1", invoices, payments, start=date(2026, 5, 1), end=date(2026, 6, 1)
    )
    assert [money.cents for money in found.running_balances()] == [10_000, 6_000]


def test_a_deposit_is_on_the_statement_but_not_in_the_balance() -> None:
    found = build_statement(
        "own-1",
        [],
        [],
        start=date(2026, 5, 1),
        end=date(2026, 6, 1),
        deposits=[
            DepositMovement(
                on=date(2026, 5, 2), contract_id="con-1", kind="received", amount=Money(30_000)
            )
        ],
    )
    assert found.balance == Money.zero()
    assert found.deposit_held == Money(30_000)


def test_late_fees_are_counted_only_inside_the_window() -> None:
    fees = [
        StatementFee(
            on=date(2026, 5, 10), invoice_number="A1", days_late=3, rate_bps=100, amount=Money(500)
        ),
        StatementFee(
            on=date(2026, 6, 10), invoice_number="A1", days_late=3, rate_bps=100, amount=Money(900)
        ),
    ]
    found = build_statement(
        "own-1", [], [], start=date(2026, 5, 1), end=date(2026, 6, 1), fees=fees
    )
    assert found.late_fees == Money(500)


def test_a_window_that_ends_before_it_starts_is_refused() -> None:
    with pytest.raises(ValidationError):
        build_statement("own-1", [], [], start=date(2026, 6, 1), end=date(2026, 5, 1))
