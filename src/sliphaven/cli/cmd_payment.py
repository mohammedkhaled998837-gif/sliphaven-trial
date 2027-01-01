"""Payments against issued invoices."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, MoneyParam, table
from sliphaven.cli.params import EventDay
from sliphaven.domain.allocation import allocate_payment
from sliphaven.domain.payment_book import book_lines, read_book
from sliphaven.domain.receipts import build_receipt, receipt_text
from sliphaven.domain.refunds import refund_invoice
from sliphaven.domain.reversal import reverse_batch, reverse_payment
from sliphaven.errors import ConflictError
from sliphaven.money import Money
from sliphaven.spec.entities import Payment
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.payments import PaymentRepository


@click.group()
def payment() -> None:
    """Record payments and read them back."""


def register(root: click.Group) -> None:
    root.add_command(payment)


@payment.command("record")
@click.option("--invoice", "invoice_id", required=True, help="Invoice id or number.")
@click.option("--amount", required=True, type=MoneyParam())
@click.option("--method", required=True, help="How it was paid: card, transfer, cash.")
@click.option("--on", "received_on", required=True, type=EventDay())
@click.option("--reference", default=None)
@click.option("--again", is_flag=True, help="It is a second payment that only looks the same.")
@click.pass_obj
def record(
    context: AppContext,
    invoice_id: str,
    amount: Money,
    method: str,
    received_on: date,
    reference: str | None,
    again: bool,
) -> None:
    """Record a payment and post the cash side to the ledger."""
    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    payments = PaymentRepository(context.connection, context.clock)
    if (
        reference
        and not again
        and payments.on_file(
            invoice.id, amount=amount, method=method, received_on=received_on, reference=reference
        )
    ):
        raise ConflictError(
            f"{amount} with that reference is already on {invoice.number} for {received_on}. "
            "Add --again if it really came twice",
            invoice=invoice.number,
        )
    payment_record = payments.record(
        invoice_id=invoice.id,
        amount=amount,
        method=method,
        received_on=received_on,
        reference=reference,
        actor=context.require_actor(),
    )
    context.emit(
        _payload(payment_record),
        f"payment {payment_record.id} of {payment_record.amount} recorded",
    )


@payment.command("reverse")
@click.argument("payment_id")
@click.option("--reason", required=True, help="What happened: bounced, charged back, keyed twice.")
@click.option("--on", "reversed_on", default=None, type=EventDay(), help="Defaults to today.")
@click.pass_obj
def reverse(context: AppContext, payment_id: str, reason: str, reversed_on: date | None) -> None:
    """Take a payment back and put the money on the invoice again.

    The payment is not deleted: it stays with the day and the reason beside it, and the invoice owes
    the amount once more, which is what the desk needs when a cheque comes back.
    """
    reversal = reverse_payment(
        context.connection,
        context.clock,
        payment_id,
        reason=reason,
        on=reversed_on or context.clock.today(),
        actor=context.require_actor(),
    )
    context.emit(
        {
            "payment": reversal.payment.id,
            "invoice": reversal.invoice.number,
            "amount_cents": reversal.amount.cents,
            "reversed_on": reversal.payment.reversed_on.isoformat()
            if reversal.payment.reversed_on
            else None,
            "reason": reversal.payment.reverse_reason,
            "outstanding_cents": reversal.invoice.outstanding.cents,
            "reopened": reversal.reopened,
        },
        f"payment {reversal.payment.id} of {reversal.amount} reversed;"
        f" {reversal.invoice.number} owes {reversal.invoice.outstanding} again",
    )


@payment.command("reverse-batch")
@click.option("--reference", required=True, help="The bank reference the whole batch carried.")
@click.option("--reason", required=True, help="What the bank said: returned, unpaid, stopped.")
@click.option("--on", "reversed_on", default=None, type=EventDay(), help="Defaults to today.")
@click.pass_obj
def reverse_batch_command(
    context: AppContext, reference: str, reason: str, reversed_on: date | None
) -> None:
    """Take back every payment on one reference, which is what a returned deposit slip is.

    A bank hands back a whole slip rather than one cheque, so the batch is one command: each payment
    keeps its own row with the day and the reason, and each invoice owes its money again.
    """
    batch = reverse_batch(
        context.connection,
        context.clock,
        reference=reference,
        reason=reason,
        on=reversed_on or context.clock.today(),
        actor=context.require_actor(),
    )
    context.emit(
        {
            "reference": batch.reference,
            "count": batch.count,
            "total_cents": batch.total.cents,
            "invoices": list(batch.invoices),
            "payments": [item.payment.id for item in batch.reversals],
        },
        f"{batch.count} payment(s) on {batch.reference} taken back, {batch.total} owed again",
    )


@payment.command("allocate")
@click.option("--owner", "owner_id", required=True)
@click.option("--amount", required=True, type=MoneyParam())
@click.option("--method", default="transfer", show_default=True)
@click.option("--on", "received_on", required=True, type=EventDay())
@click.option("--reference", default=None)
@click.option("--dry-run", is_flag=True, help="Report the split, write nothing.")
@click.pass_obj
def allocate(
    context: AppContext,
    owner_id: str,
    amount: Money,
    method: str,
    received_on: date,
    reference: str | None,
    dry_run: bool,
) -> None:
    """Spread one payment over an owner's oldest unpaid invoices."""
    result = allocate_payment(
        context.connection,
        context.clock,
        owner_id,
        amount,
        received_on=received_on,
        method=method,
        reference=reference,
        actor=context.require_actor(),
        dry_run=dry_run,
    )
    body = table(
        ["invoice", "applied"],
        [[allocation.number, str(allocation.amount)] for allocation in result.allocations],
    )
    verb = "would apply" if dry_run else "applied"
    context.emit(
        {
            "owner": result.owner_name,
            "amount_cents": result.amount.cents,
            "dry_run": dry_run,
            "allocations": [
                {
                    "invoice_id": item.invoice_id,
                    "number": item.number,
                    "amount_cents": item.amount.cents,
                }
                for item in result.allocations
            ],
        },
        body + f"\n{verb} {result.applied} for {result.owner_name}",
    )


@payment.command("list")
@click.option("--invoice", "invoice_id", required=True)
@click.pass_obj
def list_payments(context: AppContext, invoice_id: str) -> None:
    """List the payments on one invoice."""
    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    records = PaymentRepository(context.connection, context.clock).list_for_invoice(invoice.id)
    body = table(
        ["id", "received", "amount", "method", "reference", "reversed"],
        [
            [
                r.id,
                r.received_on.isoformat(),
                str(r.amount),
                r.method,
                r.reference or "-",
                r.reversed_on.isoformat() if r.reversed_on else "-",
            ]
            for r in records
        ],
    )
    context.emit({"payments": [_payload(record) for record in records]}, body)


def _payload(record: Payment) -> dict[str, object]:
    return {
        "id": record.id,
        "invoice_id": record.invoice_id,
        "amount_cents": record.amount.cents,
        "method": record.method,
        "received_on": record.received_on.isoformat(),
        "reference": record.reference,
        "reversed_on": record.reversed_on.isoformat() if record.reversed_on else None,
        "reverse_reason": record.reverse_reason,
    }


@payment.command("refund")
@click.option("--payment", "payment_id", help="Return only the excess freed on this receipt.")
@click.option("--invoice", "invoice_id", required=True, help="Invoice id or number.")
@click.option("--amount", required=True, type=MoneyParam())
@click.option("--reason", required=True, help="Why the money is going back.")
@click.option("--method", default="transfer", show_default=True, help="How it was returned.")
@click.option("--on", "refunded_on", default=None, type=EventDay(), help="Defaults to today.")
@click.pass_obj
def refund(
    context: AppContext,
    invoice_id: str,
    amount: Money,
    reason: str,
    method: str,
    refunded_on: date | None,
    payment_id: str | None,
) -> None:
    """Hand money back against an invoice that has taken it.

    A credit note reduces the bill; a write-off gives up on the debt. A refund is
    the only one of the three that moves cash out, so it is recorded against what the
    invoice has taken and what it owes goes back up by the same amount.
    """
    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    done = refund_invoice(
        context.connection,
        context.clock,
        invoice.id,
        amount=amount,
        method=method,
        reason=reason,
        on=refunded_on or context.clock.today(),
        payment_id=payment_id,
        actor=context.require_actor(),
    )
    context.emit(
        {
            "id": done.refund.id,
            "invoice": done.invoice.number,
            "amount_cents": done.amount.cents,
            "method": done.refund.method,
            "reason": done.refund.reason,
            "refunded_on": done.refund.refunded_on.isoformat(),
            "paid_cents": done.invoice.paid.cents,
            "outstanding_cents": done.invoice.outstanding.cents,
        },
        f"{done.amount} refunded against {done.invoice.number}; "
        f"{done.invoice.outstanding} is owed again",
    )


@payment.command("receipt")
@click.option("--payment", "payment_id", required=True, help="Payment id, as recorded.")
@click.pass_obj
def receipt(context: AppContext, payment_id: str) -> None:
    """Read one payment back as the slip the desk hands an owner.

    It answers the question somebody at the counter asks: what did I just pay, and what
    do I still owe. The balance is the invoice's own, read a second later, so the slip
    and the screen cannot disagree.
    """
    found = build_receipt(context.connection, context.clock, payment_id)
    context.emit(
        {
            "payment_id": found.payment.id,
            "invoice": found.invoice.number,
            "owner": found.owner_name,
            "amount_cents": found.payment.amount.cents,
            "method": found.payment.method,
            "received_on": found.payment.received_on.isoformat(),
            "reference": found.payment.reference,
            "outstanding_cents": found.outstanding_after.cents,
            "available_cents": found.available.cents,
            "settled_in_full": found.settled_in_full,
        },
        receipt_text(found),
    )


@payment.command("book")
@click.option("--from", "start", required=True, type=DateParam(), help="First day, inclusive.")
@click.option("--to", "end", required=True, type=DateParam(), help="Last day, inclusive.")
@click.option("--method", default=None, help="Only this method, e.g. cash.")
@click.pass_obj
def payments_between(context: AppContext, start: date, end: date, method: str | None) -> None:
    """List what was taken over a range of days, with the total to bank.

    The desk counts a drawer by day and by method. The total is the sum of the rows
    above it, and the per-method lines are what goes on the paying-in slip.
    """
    book = read_book(context.connection, context.clock, start=start, end=end, method=method)
    context.emit(
        {
            "from": book.start.isoformat(),
            "to": book.end.isoformat(),
            "method": book.method,
            "count": len(book.payments),
            "total_cents": book.total.cents,
            "reversed_cents": book.reversed_total.cents,
            "reversals": [_payload(p) for p in book.reversals],
            "net_cents": book.net.cents,
            "by_method_cents": {
                method_name: amount.cents for method_name, amount in book.by_method.items()
            },
            "kept_by_method_cents": {
                method_name: amount.cents for method_name, amount in book.kept_by_method().items()
            },
            "payments": [
                {
                    "id": payment.id,
                    "invoice_id": payment.invoice_id,
                    "amount_cents": payment.amount.cents,
                    "method": payment.method,
                    "received_on": payment.received_on.isoformat(),
                    "reference": payment.reference,
                    "reversed_on": payment.reversed_on.isoformat() if payment.reversed_on else None,
                }
                for payment in book.payments
            ],
        },
        "\n".join(book_lines(book)),
    )


@payment.command("import")
@click.option("--from-file", "source", required=True, type=click.Path(exists=True, path_type=str))
@click.option("--dry-run", is_flag=True, help="Match the statement and say what it would post.")
@click.pass_obj
def import_payments(context: AppContext, source: str, dry_run: bool) -> None:
    """Post a bank statement as payments against the invoices it names.

    The office types the same transfer list into the tool one line at a time. This reads the list
    instead: every row is matched to an invoice first, and a row the marina cannot place refuses the
    whole file rather than leaving half a statement posted.
    """
    from pathlib import Path

    from sliphaven.cli.kit import table
    from sliphaven.domain.bulk_payments import parse_payment_sheet, post_payments
    from sliphaven.domain.importing.csv_files import read_sheet

    rows = parse_payment_sheet(read_sheet(Path(source)))
    if any(row.received_on > context.clock.today() for row in rows):
        raise click.UsageError("a payment cannot be dated after today")
    result = post_payments(
        context.connection, context.clock, rows, actor=context.require_actor(), dry_run=dry_run
    )
    body = table(
        ["line", "invoice", "amount", "method", "received", "reference"],
        [
            [
                str(row.line),
                row.invoice,
                str(row.amount),
                row.method,
                row.received_on.isoformat(),
                row.reference or "-",
            ]
            for row in result.posted
        ],
    )
    context.emit(
        {
            "dry_run": result.dry_run,
            "count": result.count,
            "total_cents": result.total.cents,
            "payments": [
                {
                    "line": row.line,
                    "invoice": row.invoice,
                    "amount_cents": row.amount.cents,
                    "method": row.method,
                    "received_on": row.received_on.isoformat(),
                    "reference": row.reference,
                }
                for row in result.posted
            ],
            "skipped": [row.line for row in result.skipped],
        },
        body
        + (
            f"\n{result.count} payment(s), {result.total} in total, nothing written (dry run)"
            if result.dry_run
            else f"\n{result.count} payment(s), {result.total} in total, posted"
        )
        + (
            f"\nalready on file, left out: line {', '.join(str(r.line) for r in result.skipped)}"
            if result.skipped
            else ""
        ),
    )
