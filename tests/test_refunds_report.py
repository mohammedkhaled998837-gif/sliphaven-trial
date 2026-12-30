"""Money the marina handed back, and why.

The report closes the month beside the takings: what came in, what went out, and the reasons
grouped so a repeat refund shows up as a pattern rather than a surprise.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.refunds import refund_invoice
from sliphaven.domain.reports.refunds import build_refunds
from sliphaven.money import Money
from sliphaven.periods import month_bounds
from sliphaven.store.repositories.payments import PaymentRepository
from tests.cli_runner import invoke_json, ok

MAY = month_bounds(2026, 5)


@pytest.fixture()
def paid(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    PaymentRepository(connection, clock).record(
        invoice_id=invoice_id,
        amount=Money.parse("600.00"),
        method="transfer",
        received_on=date(2026, 5, 3),
        reference=None,
        actor="ops",
    )
    return connection, clock, invoice_id


def test_a_refund_is_named_with_its_bill_owner_and_reason(paid) -> None:
    connection, clock, invoice_id = paid
    refund_invoice(
        connection,
        clock,
        invoice_id,
        amount=Money.parse("100.00"),
        reason="overpaid by the owner",
        method="transfer",
        on=date(2026, 5, 1),
        actor="ops",
    )
    found = build_refunds(connection, MAY)
    assert len(found.rows) == 1
    row = found.rows[0]
    assert row.owner_name == "A. Fisher"
    assert row.invoice_number.startswith("INV-2026-")
    assert row.reason == "overpaid by the owner"
    assert row.method == "transfer"
    assert found.total == Money.parse("100.00")


def test_the_report_groups_by_method_and_reason(paid) -> None:
    connection, clock, invoice_id = paid
    for amount, method, reason, on in (
        ("100.00", "transfer", "overpaid by the owner", date(2026, 5, 1)),
        ("50.00", "cash", "goodwill after the pump failed", date(2026, 5, 1)),
        ("25.00", "cash", "goodwill after the pump failed", date(2026, 5, 1)),
    ):
        refund_invoice(
            connection,
            clock,
            invoice_id,
            amount=Money.parse(amount),
            reason=reason,
            method=method,
            on=on,
            actor="ops",
        )
    found = build_refunds(connection, MAY)
    assert found.by_method() == {
        "transfer": Money.parse("100.00"),
        "cash": Money.parse("75.00"),
    }
    assert found.by_reason() == {
        "goodwill after the pump failed": Money.parse("75.00"),
        "overpaid by the owner": Money.parse("100.00"),
    }
    assert found.total == Money.parse("175.00")
    assert found.owners == 1


def test_a_refund_outside_the_window_is_not_counted(paid) -> None:
    connection, clock, invoice_id = paid
    refund_invoice(
        connection,
        clock,
        invoice_id,
        amount=Money.parse("100.00"),
        reason="overpaid by the owner",
        method="transfer",
        on=date(2025, 12, 2),
        actor="ops",
    )
    assert build_refunds(connection, MAY).rows == ()
    assert build_refunds(connection, month_bounds(2025, 12)).total == Money.parse("100.00")


def test_a_refunded_bill_still_owes_what_came_back(paid) -> None:
    connection, clock, invoice_id = paid
    refund_invoice(
        connection,
        clock,
        invoice_id,
        amount=Money.parse("100.00"),
        reason="overpaid by the owner",
        method="transfer",
        on=date(2026, 5, 1),
        actor="ops",
    )
    from sliphaven.store.repositories.invoices import InvoiceRepository

    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    assert invoice.paid == Money.parse("500.00")
    assert invoice.outstanding == Money.parse("740.00")


def test_the_command_prints_the_lines_and_the_total(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    number = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    invoke_json(
        [
            "payment",
            "record",
            "--invoice",
            number,
            "--amount",
            "600.00",
            "--method",
            "transfer",
            "--on",
            "2026-05-03",
        ],
        db=db,
    )
    ok(
        [
            "payment",
            "refund",
            "--invoice",
            number,
            "--amount",
            "100.00",
            "--reason",
            "overpaid by the owner",
            "--method",
            "transfer",
            "--on",
            "2026-05-20",
        ],
        db=db,
    )
    payload = invoke_json(["report", "refunds", "--month", "2026-05"], db=db)[1]
    assert payload["count"] == 1
    assert payload["total_cents"] == 10000
    assert payload["by_method_cents"] == {"transfer": 10000}
    body = ok(["report", "refunds", "--month", "2026-05"], db=db)
    assert "overpaid by the owner" in body
    assert "back" in body


def test_the_refunds_can_be_read_month_by_month(paid) -> None:
    """A month says what went back; the series says whether it is happening more."""
    from sliphaven.domain.reports.refunds import refund_series

    connection, clock, invoice_id = paid
    refund_invoice(
        connection,
        clock,
        invoice_id,
        amount=Money.parse("100.00"),
        reason="overpaid by the owner",
        method="transfer",
        on=date(2026, 5, 1),
        actor="ops",
    )
    series = refund_series(connection, months=3, ending=month_bounds(2026, 5))
    assert [label for label, _found in series] == ["2026-03", "2026-04", "2026-05"]
    assert series[-1][1].total == Money.parse("100.00")
    assert series[0][1].total.is_zero
