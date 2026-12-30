"""Settling an invoice: payments and credit notes."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.errors import ConflictError, ValidationError
from sliphaven.money import Money
from sliphaven.periods import month_bounds
from sliphaven.spec.enums import Account
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerRepository
from tests.scenarios import billed_invoice, pay

MAY = month_bounds(2026, 5)


def test_payments_settle_the_invoice_and_move_cash(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    invoice_id = billed_invoice(connection, clock, yard)
    pay(connection, clock, invoice_id, "240.00", reference="RCPT-1")
    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    assert invoice.outstanding == Money.parse("1000.00")
    ledger = LedgerRepository(connection, clock)
    assert ledger.balance(Account.CASH) == Money.parse("240.00")
    assert ledger.balance(Account.RECEIVABLE) == Money.parse("1000.00")
    with pytest.raises(ConflictError):
        pay(connection, clock, invoice_id, "5000.00")
    with pytest.raises(ValidationError):
        pay(connection, clock, invoice_id, "0.00")


def test_a_credit_note_reduces_what_the_invoice_owes(
    connection: sqlite3.Connection,
    clock,
    yard: dict[str, object],  # type: ignore[no-untyped-def]
) -> None:
    from sliphaven.store.repositories.credit_notes import CreditNoteRepository

    invoice_id = billed_invoice(connection, clock, yard)
    pay(connection, clock, invoice_id, "240.00")
    notes = CreditNoteRepository(connection, clock)
    note = notes.issue(
        invoice_id=invoice_id,
        amount=Money.parse("100.00"),
        reason="Goodwill for the noise",
        issued_on=date(2026, 5, 20),
        actor="ops",
    )
    assert note.number == "CRN-2026-0001"
    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    assert invoice.credited == Money.parse("100.00")
    assert invoice.outstanding == Money.parse("900.00")  # 1240 - 240 paid - 100 credited
    assert notes.list_for_invoice(invoice_id) == [note]
    ledger = LedgerRepository(connection, clock)
    assert ledger.balance(Account.RECEIVABLE) == Money.parse("900.00")
    assert sum(ledger.trial_balance().values()) == 0
    with pytest.raises(ConflictError):
        notes.issue(
            invoice_id=invoice_id,
            amount=Money.parse("5000.00"),
            reason="Too much",
            issued_on=date(2026, 5, 21),
            actor="ops",
        )
    with pytest.raises(ValidationError):
        notes.issue(
            invoice_id=invoice_id,
            amount=Money.zero(),
            reason="Nothing",
            issued_on=date(2026, 5, 21),
            actor="ops",
        )
