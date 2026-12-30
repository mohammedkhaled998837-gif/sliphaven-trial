"""Chasing an unpaid invoice: what counts as due, and what a reminder records."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.invoicing.posting import void_invoice
from sliphaven.domain.reminders import reminders_due
from sliphaven.errors import ConflictError, ValidationError
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from sliphaven.spec.enums import InvoiceStatus
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.payments import PaymentRepository
from sliphaven.store.repositories.reminders import ReminderRepository
from tests import factories

MAY = month_bounds(2026, 5)


def an_invoice(  # type: ignore[no-untyped-def]
    connection: sqlite3.Connection,
    clock: FixedClock,
    *,
    issued: bool = True,
    subject: str = "ctr_1",
):
    """One invoice for May, issued unless the test needs a draft."""
    return InvoiceRepository(connection, clock).create(
        subject_kind="contract",
        subject_id=subject,
        period=MAY,
        lines=[factories.charge_line(amount=Money.parse("1240.00"))],
        issue=issued,
        actor="ops",
    )


def test_a_reminder_records_the_day_the_channel_and_the_note(
    connection: sqlite3.Connection, clock: FixedClock
) -> None:
    invoice = an_invoice(connection, clock)
    record = ReminderRepository(connection, clock).record(
        invoice_id=invoice.id,
        sent_on=date(2026, 5, 1),
        channel="email",
        note="First chase",
        actor="ops",
    )
    assert record.invoice_id == invoice.id
    assert record.channel == "email"
    assert record.sent_on == date(2026, 5, 1)
    assert ReminderRepository(connection, clock).last_sent(invoice.id) == date(2026, 5, 1)


def test_a_settled_invoice_needs_no_reminder(
    connection: sqlite3.Connection, clock: FixedClock
) -> None:
    invoice = an_invoice(connection, clock)
    PaymentRepository(connection, clock).record(
        invoice_id=invoice.id,
        amount=Money.parse("1240.00"),
        method="transfer",
        received_on=date(2026, 5, 10),
        reference=None,
        actor="ops",
    )
    with pytest.raises(ConflictError, match="nothing to remind"):
        ReminderRepository(connection, clock).record(
            invoice_id=invoice.id,
            sent_on=date(2026, 5, 1),
            channel="email",
            note="",
            actor="ops",
        )


def test_a_reminder_cannot_be_dated_in_the_future(
    connection: sqlite3.Connection, clock: FixedClock
) -> None:
    invoice = an_invoice(connection, clock)
    with pytest.raises(ValidationError, match="after today"):
        ReminderRepository(connection, clock).record(
            invoice_id=invoice.id,
            sent_on=date(2026, 5, 2),
            channel="email",
            note="",
            actor="ops",
        )


def test_an_unknown_channel_is_refused(connection: sqlite3.Connection, clock: FixedClock) -> None:
    invoice = an_invoice(connection, clock)
    with pytest.raises(ValidationError, match="known channel"):
        ReminderRepository(connection, clock).record(
            invoice_id=invoice.id,
            sent_on=date(2026, 5, 1),
            channel="carrier-pigeon",
            note="",
            actor="ops",
        )


def test_an_owing_invoice_is_due_and_a_chased_one_is_not(
    connection: sqlite3.Connection, clock: FixedClock
) -> None:
    invoice = an_invoice(connection, clock)
    due = reminders_due(connection, clock, on=date(2026, 5, 1))
    assert [item.invoice.id for item in due] == [invoice.id]
    assert due[0].never_chased
    ReminderRepository(connection, clock).record(
        invoice_id=invoice.id,
        sent_on=date(2026, 5, 1),
        channel="phone",
        note="",
        actor="ops",
    )
    assert reminders_due(connection, clock, on=date(2026, 5, 5)) == ()
    assert [item.invoice.id for item in reminders_due(connection, clock, on=date(2026, 5, 20))] == [
        invoice.id
    ]


def test_a_draft_or_void_invoice_is_never_chased(
    connection: sqlite3.Connection, clock: FixedClock
) -> None:
    draft = an_invoice(connection, clock, issued=False)
    voided = an_invoice(connection, clock, subject="ctr_2")
    void_invoice(connection, clock, voided.id, reason="Raised twice", actor="ops")
    assert InvoiceRepository(connection, clock).get(voided.id).status is InvoiceStatus.VOID
    assert reminders_due(connection, clock, on=date(2026, 5, 1)) == ()
    assert draft.status is InvoiceStatus.DRAFT


def test_the_oldest_invoice_is_chased_first(
    connection: sqlite3.Connection, clock: FixedClock
) -> None:
    older = an_invoice(connection, clock)
    newer = InvoiceRepository(connection, clock).create(
        subject_kind="contract",
        subject_id="ctr_2",
        period=DateRange(date(2026, 6, 1), date(2026, 7, 1)),
        lines=[factories.charge_line(amount=Money.parse("100.00"))],
        issue=True,
        actor="ops",
    )
    due = reminders_due(connection, clock, on=date(2026, 6, 1))
    assert [item.invoice.id for item in due] == [older.id, newer.id]
    assert [item.invoice.number for item in due] == ["INV-2026-0001", "INV-2026-0002"]
