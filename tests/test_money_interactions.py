"""Features meeting each other: an invoice, a credit, a payment and a void.

Each test here runs two or three of the money paths together, because the
mistakes that matter live where they meet: a month that was voided and must be
billed again, a credit that has to come off the revenue the invoice charged, a
payment that has to reach a stay invoice, and an aging report asked about a past
date.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from sliphaven.clock import FixedClock
from sliphaven.domain.allocation import allocate_payment
from sliphaven.domain.invoicing.posting import void_invoice
from sliphaven.domain.invoicing.run import bill_contracts
from sliphaven.domain.invoicing.stay_close import close_stay
from sliphaven.domain.reports.aging import build_aging
from sliphaven.errors import ConflictError
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds
from sliphaven.spec.enums import Account, InvoiceStatus, StayStatus
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.ledger import LedgerRepository
from sliphaven.store.repositories.stays import StayRepository
from tests.scenarios import credit, open_stay, pay

MAY = month_bounds(2026, 5)


@pytest.fixture()
def yard(connection: sqlite3.Connection, clock: FixedClock, billed_owner: dict):
    """The shared monthly contract, ready to bill at 1240.00 a month."""
    return connection, clock, billed_owner


def test_a_voided_month_can_be_billed_again(yard):
    connection, clock, _ids = yard
    first = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = first.created[0].invoice_id or ""
    void_invoice(connection, clock, invoice_id, reason="Raised on the wrong berth", actor="ops")
    again = bill_contracts(connection, clock, period=MAY, actor="ops")
    assert len(again.created) == 1
    assert again.created[0].invoice_id != invoice_id
    live = InvoiceRepository(connection, clock).list_all(status=InvoiceStatus.ISSUED)
    assert [invoice.id for invoice in live] == [again.created[0].invoice_id]
    ledger = LedgerRepository(connection, clock)
    assert ledger.balance(Account.RECEIVABLE) == Money.parse("1240.00")
    assert sum(ledger.trial_balance().values()) == 0


def test_a_credit_note_comes_off_the_revenue_the_invoice_charged(yard):
    connection, clock, _ids = yard
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    credit(connection, clock, invoice_id, "240.00")
    ledger = LedgerRepository(connection, clock)
    assert ledger.balance(Account.BERTH_REVENUE) == Money.parse("-1000.00")
    assert ledger.balance(Account.OTHER_REVENUE).is_zero
    assert sum(ledger.trial_balance().values()) == 0
    invoice = InvoiceRepository(connection, clock).get(invoice_id)
    assert invoice.outstanding == Money.parse("1000.00")


def test_a_credit_note_splits_over_the_kinds_the_invoice_charged(
    connection: sqlite3.Connection, clock: FixedClock, yard
):
    connection, clock, _ids = yard
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    credit(connection, clock, invoice_id, "124.00")
    ledger = LedgerRepository(connection, clock)
    assert ledger.balance(Account.BERTH_REVENUE) == Money.parse("-1116.00")
    assert ledger.balance(Account.OTHER_REVENUE).is_zero
    assert sum(ledger.trial_balance().values()) == 0


def test_a_payment_reaches_a_stay_invoice(connection: sqlite3.Connection, clock: FixedClock, yard):
    connection, clock, ids = yard
    stay = open_stay(
        connection,
        clock,
        ids,
        period=DateRange(date(2026, 6, 1), date(2026, 6, 4)),
        checked_in=True,
    )
    from sliphaven.domain.invoicing.stay_close import close_stay

    closed = close_stay(
        connection,
        clock,
        marina_id=ids["marina"].id,
        stay_id=stay.id,
        checked_out_on=date(2026, 6, 4),
        actor="ops",
    )
    invoice_id = closed.invoice.id
    result = allocate_payment(
        connection,
        clock,
        ids["owner"].id,
        Money.parse("100.00"),
        received_on=date(2026, 6, 5),
        method="card",
        reference=None,
        actor="ops",
    )
    assert [allocation.invoice_id for allocation in result.allocations] == [invoice_id]
    assert InvoiceRepository(connection, clock).get(invoice_id).paid == Money.parse("100.00")


def test_aging_reads_the_balance_as_it_stood_that_day(yard):
    connection, clock, _ids = yard
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    pay(connection, clock, invoice_id, "1240.00", on=date(2026, 6, 10))
    repository = InvoiceRepository(connection, clock)
    issued = repository.list_all(status=InvoiceStatus.ISSUED)
    before = build_aging(
        issued, date(2026, 6, 1), settled=repository.settled_as_of(date(2026, 6, 1))
    )
    assert before.total == Money.parse("1240.00")
    after = build_aging(
        issued, date(2026, 7, 1), settled=repository.settled_as_of(date(2026, 7, 1))
    )
    assert after.total.is_zero
    assert after.rows == ()


def test_a_write_off_closes_the_balance_every_report_reads(yard):
    connection, clock, _ids = yard
    from sliphaven.domain.reports.aging import build_aging

    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    invoices = InvoiceRepository(connection, clock)
    credit(connection, clock, invoice_id, "100.00")
    pay(connection, clock, invoice_id, "200.00")
    written = invoices.write_off(
        invoice_id,
        Money.parse("940.00"),
        reason="Owner gone, no forwarding address",
        written_on=date(2026, 8, 1),
        actor="ops",
    )
    assert written.outstanding.is_zero
    ledger = LedgerRepository(connection, clock)
    assert ledger.balance(Account.BAD_DEBT) == Money.parse("940.00")
    assert ledger.balance(Account.RECEIVABLE).is_zero
    assert sum(ledger.trial_balance().values()) == 0
    report = build_aging(invoices.list_all(status=InvoiceStatus.ISSUED), date(2026, 9, 1))
    assert report.rows == ()
    assert report.total.is_zero


def test_a_write_off_cannot_exceed_what_is_still_owed(yard):
    connection, clock, _ids = yard
    from sliphaven.errors import ConflictError

    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    with pytest.raises(ConflictError):
        InvoiceRepository(connection, clock).write_off(
            invoice_id,
            Money.parse("2000.00"),
            reason="Too much",
            written_on=date(2026, 8, 1),
            actor="ops",
        )


def test_every_report_stops_calling_a_written_off_invoice_a_debt(yard):
    connection, clock, _ids = yard
    from sliphaven.domain.reports.earnings import arrears_by_owner
    from sliphaven.observability.metrics import collect_metrics

    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    invoices = InvoiceRepository(connection, clock)
    assert invoices.outstanding_total() == Money.parse("1240.00")
    assert arrears_by_owner(connection)[0].outstanding == Money.parse("1240.00")

    invoices.write_off(
        invoice_id,
        Money.parse("1240.00"),
        reason="Owner gone",
        written_on=date(2026, 8, 1),
        actor="ops",
    )
    assert invoices.outstanding_total().is_zero
    assert arrears_by_owner(connection) == []
    samples = {
        sample.name: sample.value for sample in collect_metrics(connection, today=date(2026, 8, 2))
    }
    assert samples["invoices_outstanding_cents"] == 0


def test_an_overdue_invoice_is_not_chased_once_it_is_written_off(yard):
    connection, clock, _ids = yard
    from sliphaven.domain.reports.overdue import overdue_invoices

    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    assert len(overdue_invoices(connection, today=date(2026, 9, 1), grace_days=0)) == 1
    InvoiceRepository(connection, clock).write_off(
        invoice_id,
        Money.parse("1240.00"),
        reason="Owner gone",
        written_on=date(2026, 8, 1),
        actor="ops",
    )
    assert overdue_invoices(connection, today=date(2026, 9, 1), grace_days=0) == []


def test_arrears_can_answer_for_a_past_day(yard):
    connection, clock, _ids = yard
    from sliphaven.domain.reports.earnings import arrears_by_owner

    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    pay(connection, clock, invoice_id, "1240.00", on=date(2026, 6, 10))
    assert arrears_by_owner(connection) == []
    before = arrears_by_owner(connection, as_of=date(2026, 6, 1))
    assert [row.outstanding for row in before] == [Money.parse("1240.00")]


def test_the_write_off_report_reads_the_decision_not_the_gap(yard):
    connection, clock, _ids = yard
    from sliphaven.domain.reports.writeoffs import build_write_off_report

    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    invoices = InvoiceRepository(connection, clock)
    credit(connection, clock, invoice_id, "100.00")
    invoices.write_off(
        invoice_id,
        Money.parse("940.00"),
        reason="Owner gone, no forwarding address",
        written_on=date(2026, 8, 1),
        actor="ops",
    )
    report = build_write_off_report(connection, DateRange(date(2026, 8, 1), date(2026, 9, 1)))
    assert report.count == 1
    assert report.total == Money.parse("940.00")
    assert report.rows[0].invoice_number == invoices.get(invoice_id).number
    assert report.by_owner() == {"A. Fisher": Money.parse("940.00")}
    empty = build_write_off_report(connection, DateRange(date(2026, 6, 1), date(2026, 7, 1)))
    assert empty.count == 0
    assert empty.total.is_zero


def test_voiding_a_written_off_invoice_takes_the_write_off_back(yard):
    """A write-off is a decision about a debt; voiding says the debt never existed.

    Leaving the write-off behind left the customer holding a credit for an invoice
    nobody owed: receivable went to -100.00 and bad debt stayed charged.
    """
    connection, clock, _ids = yard
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    invoices = InvoiceRepository(connection, clock)
    invoices.write_off(
        invoice_id,
        Money.parse("100.00"),
        reason="Owner has left the country",
        written_on=date(2026, 7, 1),
        actor="ops",
    )
    void_invoice(connection, clock, invoice_id, reason="Raised on the wrong berth", actor="ops")
    ledger = LedgerRepository(connection, clock)
    assert ledger.balance(Account.RECEIVABLE).is_zero
    assert ledger.balance(Account.BAD_DEBT).is_zero
    assert invoices.get(invoice_id).written_off.is_zero
    assert set(ledger.trial_balance().values()) == {0}


def test_a_chased_invoice_stops_being_chased_once_it_is_paid(yard):
    """A reminder is a record of a conversation; the payment is what closes the chase."""
    connection, clock, _ids = yard
    from sliphaven.domain.reminders import reminders_due
    from sliphaven.store.repositories.reminders import ReminderRepository

    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    reminders = ReminderRepository(connection, clock)
    assert [item.invoice.id for item in reminders_due(connection, clock, on=date(2026, 5, 1))] == [
        invoice_id
    ]
    reminders.record(
        invoice_id=invoice_id,
        sent_on=date(2026, 5, 1),
        channel="email",
        note="First chase",
        actor="ops",
    )
    assert reminders_due(connection, clock, on=date(2026, 5, 5)) == ()
    pay(connection, clock, invoice_id, "1240.00", on=date(2026, 5, 6))
    assert reminders_due(connection, clock, on=date(2026, 6, 1)) == ()
    assert [item.sent_on for item in reminders.list_for_invoice(invoice_id)] == [date(2026, 5, 1)]


def test_a_credit_a_payment_and_a_write_off_settle_one_invoice(yard):
    """Three different ways to reduce a debt, on the same invoice, adding to zero.

    A credit note, a payment and a write-off all move the receivable, and each
    posts to a different account. If any of them double counts or misses the
    written-off part, the invoice still shows a balance or the ledger stops
    balancing.
    """
    connection, clock, _ids = yard
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    credit(connection, clock, invoice_id, "240.00")
    pay(connection, clock, invoice_id, "500.00")
    invoices = InvoiceRepository(connection, clock)
    invoices.write_off(
        invoice_id,
        Money.parse("500.00"),
        reason="Owner has left the country",
        written_on=date(2026, 7, 1),
        actor="ops",
    )
    invoice = invoices.get(invoice_id)
    assert invoice.credited == Money.parse("240.00")
    assert invoice.paid == Money.parse("500.00")
    assert invoice.written_off == Money.parse("500.00")
    assert invoice.outstanding.is_zero
    ledger = LedgerRepository(connection, clock)
    assert ledger.balance(Account.RECEIVABLE).is_zero
    assert ledger.balance(Account.BAD_DEBT) == Money.parse("500.00")
    assert ledger.balance(Account.CASH) == Money.parse("500.00")
    assert ledger.balance(Account.BERTH_REVENUE) == Money.parse("-1000.00")
    assert sum(ledger.trial_balance().values()) == 0


def test_a_credited_month_cannot_be_voided_and_re_billed(yard):
    """A credit note has already moved money against the invoice.

    Voiding takes the invoice's own postings back; it cannot take back a credit
    note the office issued, so the run refuses instead of leaving the credit
    posted against an invoice nobody can see.
    """
    connection, clock, _ids = yard
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    credit(connection, clock, invoice_id, "240.00")
    with pytest.raises(ConflictError, match="has been credited"):
        void_invoice(connection, clock, invoice_id, reason="Raised on the wrong berth", actor="ops")
    again = bill_contracts(connection, clock, period=MAY, actor="ops")
    assert again.created == ()
    assert len(again.already_invoiced) == 1
    ledger = LedgerRepository(connection, clock)
    assert ledger.balance(Account.RECEIVABLE) == Money.parse("1000.00")
    assert ledger.balance(Account.BERTH_REVENUE) == Money.parse("-1000.00")


def test_one_payment_settles_a_stay_invoice_before_a_contract_invoice(yard):
    """The oldest debt is settled first, whatever kind of invoice raised it."""
    connection, clock, ids = yard
    stay = open_stay(connection, clock, ids, period=DateRange(date(2026, 5, 1), date(2026, 5, 4)))
    StayRepository(connection, clock).set_status(stay.id, StayStatus.CHECKED_IN, actor="ops")
    closed = close_stay(
        connection,
        clock,
        marina_id=ids["marina"].id,  # type: ignore[attr-defined]
        stay_id=stay.id,
        checked_out_on=date(2026, 5, 4),
        actor="ops",
    )
    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    stay_invoice = closed.invoice.id
    contract_invoice = run.created[0].invoice_id or ""
    result = allocate_payment(
        connection,
        clock,
        ids["owner"].id,  # type: ignore[attr-defined]
        Money.parse("500.00"),
        received_on=date(2026, 6, 15),
        method="transfer",
        reference="BGC-9",
        actor="ops",
    )
    stay_total = closed.invoice.total
    assert stay_total < Money.parse("500.00")
    assert [item.invoice_id for item in result.allocations] == [stay_invoice, contract_invoice]
    assert result.allocations[0].amount == stay_total
    assert Money.sum(item.amount for item in result.allocations) == Money.parse("500.00")
    invoices = InvoiceRepository(connection, clock)
    assert invoices.get(stay_invoice).outstanding.is_zero
    assert invoices.get(contract_invoice).outstanding == (
        Money.parse("1240.00") - (Money.parse("500.00") - stay_total)
    )


def test_a_reminder_survives_the_void_that_ends_the_chase(yard):
    """The record of the conversations stays; the invoice stops being chased."""
    connection, clock, _ids = yard
    from sliphaven.domain.reminders import reminders_due
    from sliphaven.store.repositories.reminders import ReminderRepository

    run = bill_contracts(connection, clock, period=MAY, actor="ops")
    invoice_id = run.created[0].invoice_id or ""
    reminders = ReminderRepository(connection, clock)
    reminders.record(
        invoice_id=invoice_id, sent_on=date(2026, 5, 1), channel="post", note="Letter", actor="ops"
    )
    void_invoice(connection, clock, invoice_id, reason="Raised twice", actor="ops")
    assert reminders_due(connection, clock, on=date(2026, 7, 1)) == ()
    assert [item.channel for item in reminders.list_for_invoice(invoice_id)] == ["post"]
