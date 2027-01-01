"""What came in at the desk, day by day and method by method.

The office checks this against the drawer and the bank slip, so the tests pin the
two things that can go wrong in a cash-up: a payment counted on the wrong day, and
a total that does not equal the sum of the methods.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.reports.takings import build_takings
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from sliphaven.store.repositories.payments import PaymentRepository
from tests.cli_runner import invoke_json, ok

MAY = month_bounds(2026, 5)
WINDOW = DateRange(date(2026, 6, 1), date(2026, 7, 1))


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    return connection, clock, run.created[0].invoice_id or ""


def _pay(
    connection: sqlite3.Connection,
    clock: FixedClock,
    invoice_id: str,
    amount: str,
    *,
    method: str,
    on: date,
) -> None:
    PaymentRepository(connection, clock).record(
        invoice_id=invoice_id,
        amount=Money.parse(amount),
        method=method,
        received_on=on,
        reference=None,
        actor="ops",
    )


def test_a_day_groups_its_methods(yard) -> None:
    connection, clock, invoice_id = yard
    _pay(connection, clock, invoice_id, "200.00", method="cash", on=date(2026, 6, 2))
    _pay(connection, clock, invoice_id, "300.00", method="transfer", on=date(2026, 6, 2))
    found = build_takings(connection, WINDOW)
    assert len(found.rows) == 1
    assert found.rows[0].by_method == {
        "cash": Money.parse("200.00"),
        "transfer": Money.parse("300.00"),
    }
    assert found.rows[0].count == 2
    assert found.rows[0].total == Money.parse("500.00")


def test_days_are_listed_in_order_and_counted_separately(yard) -> None:
    connection, clock, invoice_id = yard
    _pay(connection, clock, invoice_id, "50.00", method="cash", on=date(2026, 6, 4))
    _pay(connection, clock, invoice_id, "70.00", method="cash", on=date(2026, 6, 2))
    found = build_takings(connection, WINDOW)
    assert [row.day for row in found.rows] == [date(2026, 6, 2), date(2026, 6, 4)]
    assert found.count == 2
    assert found.days == 2


def test_the_methods_total_equals_the_days(yard) -> None:
    connection, clock, invoice_id = yard
    _pay(connection, clock, invoice_id, "50.00", method="cash", on=date(2026, 6, 2))
    _pay(connection, clock, invoice_id, "20.00", method="card", on=date(2026, 6, 3))
    _pay(connection, clock, invoice_id, "30.00", method="cash", on=date(2026, 6, 3))
    found = build_takings(connection, WINDOW)
    assert found.by_method() == {"cash": Money.parse("80.00"), "card": Money.parse("20.00")}
    assert found.total == Money.parse("100.00")
    assert Money.sum(found.by_method().values()) == found.total
    assert found.methods[0] == "cash"


def test_a_payment_outside_the_window_is_left_out(yard) -> None:
    connection, clock, invoice_id = yard
    _pay(connection, clock, invoice_id, "50.00", method="cash", on=date(2026, 5, 31))
    _pay(connection, clock, invoice_id, "60.00", method="cash", on=date(2026, 7, 1))
    assert build_takings(connection, WINDOW).rows == ()
    inside = build_takings(connection, DateRange(date(2026, 5, 1), date(2026, 8, 1)))
    assert [row.day for row in inside.rows] == [date(2026, 5, 31), date(2026, 7, 1)]


def test_a_window_with_no_payments_reads_as_nothing(yard) -> None:
    connection, _clock, _invoice_id = yard
    found = build_takings(connection, WINDOW)
    assert found.rows == ()
    assert found.total.is_zero
    assert found.count == 0
    assert found.methods == ()


def test_the_command_prints_a_column_per_method_and_a_total(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    reference = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    for amount, method, on in (
        ("100.00", "cash", "2026-06-02"),
        ("250.00", "transfer", "2026-06-02"),
    ):
        ok(
            [
                "payment",
                "record",
                "--invoice",
                reference,
                "--amount",
                amount,
                "--method",
                method,
                "--on",
                on,
            ],
            db=db,
        )
    payload = invoke_json(["report", "takings", "--month", "2026-06"], db=db)[1]
    assert payload["methods"] == ["transfer", "cash"]
    assert payload["total_cents"] == 35000
    assert payload["count"] == 2
    assert payload["by_method_cents"] == {"cash": 10000, "transfer": 25000}
    body = ok(["report", "takings", "--month", "2026-06"], db=db)
    assert "total" in body
    assert "2 payment(s)" in body


def test_money_taken_back_lands_on_the_reversal_day(yard) -> None:
    """The drawer counted the cheque the day it arrived, the reversal belongs to July."""
    connection, clock, invoice_id = yard
    _pay(connection, clock, invoice_id, "200.00", method="cheque", on=date(2026, 6, 2))
    payments = PaymentRepository(connection, clock)
    first = payments.list_for_invoice(invoice_id)[0]
    payments.reverse(first.id, on=date(2026, 7, 2), reason="the cheque bounced", actor="ops")
    found = build_takings(connection, WINDOW)
    assert found.total == Money.parse("200.00")
    assert found.reversed_total.is_zero
    assert found.net == Money.parse("200.00")
    assert found.rows[0].net == Money.parse("200.00")
    found = build_takings(connection, DateRange(date(2026, 7, 1), date(2026, 8, 1)))
    assert found.reversed_total == Money.parse("200.00")
    assert found.net == Money.parse("-200.00")
    assert found.reversed_by_method() == {"cheque": Money.parse("200.00")}
    assert found.rows[0].net == Money.parse("-200.00")
