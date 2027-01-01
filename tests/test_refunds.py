"""Handing money back.

A credit note reduces the bill and a write-off gives up on the debt; a refund is the
only one of the three that moves cash out of the marina. These tests hold it to the
two things that make it safe: it can never exceed what the invoice took in, and the
books still balance afterwards — the invoice owes the money again, the ledger says
the cash left, and the integrity checks agree.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.integrity import run_checks
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.refunds import refund_invoice
from sliphaven.errors import RuleViolation, ValidationError
from sliphaven.money import Money
from sliphaven.periods import month_bounds
from sliphaven.spec.enums import Account
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerRepository
from sliphaven.store.repositories.payments import PaymentRepository
from sliphaven.store.repositories.refunds import RefundRepository
from tests.cli_runner import invoke_json, invoke_streams, ok

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    PaymentRepository(connection, clock).record(
        invoice_id=invoice_id,
        amount=Money.parse("400.00"),
        method="transfer",
        received_on=date(2026, 6, 1),
        reference=None,
        actor="ops",
    )
    return connection, clock, invoice_id


def _refund(connection: sqlite3.Connection, clock: FixedClock, invoice_id: str, amount: str):
    return refund_invoice(
        connection,
        clock,
        invoice_id,
        amount=Money.parse(amount),
        method="transfer",
        reason="boat left a month early",
        on=clock.today(),
        actor="ops",
    )


def test_a_refund_moves_the_money_and_the_balance(yard) -> None:
    connection, clock, invoice_id = yard
    done = _refund(connection, clock, invoice_id, "100.00")
    assert done.amount == Money.parse("100.00")
    assert done.invoice.paid == Money.parse("300.00")
    assert done.invoice.outstanding == Money.parse("940.00")
    ledger = LedgerRepository(connection, clock)
    assert ledger.balance(Account.CASH) == Money.parse("300.00")
    assert ledger.balance(Account.RECEIVABLE) == Money.parse("940.00")


def test_a_refund_cannot_exceed_what_the_invoice_took(yard) -> None:
    connection, clock, invoice_id = yard
    with pytest.raises(RuleViolation, match="has not taken that much"):
        _refund(connection, clock, invoice_id, "500.00")
    assert RefundRepository(connection, clock).for_invoice(invoice_id) == ()


def test_the_refunds_on_an_invoice_add_up_to_its_payments_at_most(yard) -> None:
    connection, clock, invoice_id = yard
    _refund(connection, clock, invoice_id, "300.00")
    with pytest.raises(RuleViolation):
        _refund(connection, clock, invoice_id, "200.00")
    assert RefundRepository(connection, clock).total_for_invoice(invoice_id) == Money.parse(
        "300.00"
    )
    assert InvoiceRepository(connection, clock).get(invoice_id).paid == Money.parse("100.00")


def test_a_refund_needs_a_reason_and_a_day_that_has_happened(yard) -> None:
    connection, clock, invoice_id = yard
    with pytest.raises(ValidationError, match="reason"):
        refund_invoice(
            connection,
            clock,
            invoice_id,
            amount=Money.parse("10.00"),
            method="cash",
            reason="no",
            on=date(2026, 6, 10),
            actor="ops",
        )
    with pytest.raises(ValidationError, match="after today"):
        refund_invoice(
            connection,
            clock,
            invoice_id,
            amount=Money.parse("10.00"),
            method="cash",
            reason="boat left early",
            on=date(2030, 1, 1),
            actor="ops",
        )


def test_the_books_still_pass_the_integrity_checks(yard) -> None:
    connection, clock, invoice_id = yard
    _refund(connection, clock, invoice_id, "100.00")
    report = run_checks(connection)
    assert report.is_clean, report.findings


def test_the_collections_report_nets_the_refund(yard) -> None:
    from sliphaven.domain.reports.collections import build_collections

    connection, clock, invoice_id = yard
    _refund(connection, clock, invoice_id, "100.00")
    found = build_collections(connection, MAY)
    assert found.refunded == Money.parse("100.00")
    assert found.collected == Money.parse("-100.00")
    assert found.still_owed == Money.parse("1340.00")
    assert found.balances


def test_the_command_records_the_refund(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    reference = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    ok(
        [
            "payment",
            "record",
            "--invoice",
            reference,
            "--amount",
            "400.00",
            "--method",
            "transfer",
            "--on",
            "2026-06-01",
        ],
        db=db,
    )
    payload = invoke_json(
        [
            "payment",
            "refund",
            "--invoice",
            reference,
            "--amount",
            "100.00",
            "--reason",
            "boat left a month early",
        ],
        db=db,
    )[1]
    assert payload["paid_cents"] == 30000
    assert payload["outstanding_cents"] == 94000
    body = ok(
        [
            "payment",
            "refund",
            "--invoice",
            reference,
            "--amount",
            "200.00",
            "--reason",
            "owner sold the boat",
        ],
        db=db,
    )
    assert "refunded against" in body
    partial = invoke_json(
        [
            "payment",
            "refund",
            "--invoice",
            reference,
            "--amount",
            "50.00",
            "--reason",
            "partial return",
        ],
        db=db,
    )[1]
    assert partial["paid_cents"] == 5000
    status, _, errors = invoke_streams(
        [
            "payment",
            "refund",
            "--invoice",
            reference,
            "--amount",
            "50.01",
            "--reason",
            "one too many",
        ],
        db=db,
    )
    assert status == 1
    assert "rule.rejected" in errors
