"""The slip the desk hands an owner.

A receipt answers one question at the counter: what did I just pay, and what do I still
owe. The tests hold it to the invoice's own balance, so the slip and the screen cannot
disagree, and to naming the owner rather than an identifier.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.receipts import build_receipt, receipt_text
from sliphaven.money import Money
from sliphaven.periods import month_bounds
from sliphaven.store.repositories.payments import PaymentRepository
from tests.cli_runner import invoke_json, ok

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    payment = PaymentRepository(connection, clock).record(
        invoice_id=invoice_id,
        amount=Money.parse("400.00"),
        method="cash",
        received_on=date(2026, 5, 2),
        reference="desk-17",
        actor="ops",
    )
    return connection, clock, invoice_id, payment.id


def test_the_slip_carries_the_payment_the_owner_and_the_balance(yard) -> None:
    connection, clock, invoice_id, payment_id = yard
    found = build_receipt(connection, clock, payment_id)
    assert found.owner_name == "A. Fisher"
    assert found.payment.amount == Money.parse("400.00")
    assert found.outstanding_after == Money.parse("840.00")
    assert not found.settled_in_full
    assert found.invoice.id == invoice_id


def test_the_slip_says_nothing_is_owed_when_the_bill_is_cleared(yard) -> None:
    connection, clock, invoice_id, payment_id = yard
    PaymentRepository(connection, clock).record(
        invoice_id=invoice_id,
        amount=Money.parse("840.00"),
        method="transfer",
        received_on=date(2026, 5, 3),
        reference=None,
        actor="ops",
    )
    found = build_receipt(connection, clock, payment_id)
    assert found.settled_in_full
    assert "nothing owed" in receipt_text(found)


def test_the_slip_reads_in_the_order_a_person_reads_it(yard) -> None:
    connection, clock, _invoice_id, payment_id = yard
    text = receipt_text(build_receipt(connection, clock, payment_id))
    lines = text.splitlines()
    assert lines[0] == "receipt for A. Fisher"
    assert "INV-2026-0001" in lines[1]
    assert "cash" in lines[2]
    assert "desk-17" in lines[3]
    assert lines[4].startswith("  balance")


def test_the_command_prints_the_slip(cli_yard: dict[str, object]) -> None:
    from tests.cli_yard import billed_contract

    db = cli_yard["db"]
    billed_contract(db, cli_yard, "2026-05")  # type: ignore[arg-type]
    reference = invoke_json(["invoice", "list"], db=db)[1]["invoices"][0]["number"]
    payment = invoke_json(
        [
            "payment",
            "record",
            "--invoice",
            reference,
            "--amount",
            "400.00",
            "--method",
            "cash",
            "--on",
            "2026-05-02",
        ],
        db=db,
    )[1]
    payload = invoke_json(["payment", "receipt", "--payment", payment["id"]], db=db)[1]
    assert payload["amount_cents"] == 40000
    assert payload["outstanding_cents"] == 84000
    body = ok(["payment", "receipt", "--payment", payment["id"]], db=db)
    assert "receipt for" in body
    assert "still owed" in body
