"""Taking money off an invoice that has already been raised.

Two commands adjust an invoice without raising a new one: a write-off gives up on
an amount that will not be collected, and a credit note hands back money the
invoice already took. They are here, apart from the commands that raise and send
invoices, because they are the ones an accountant reaches for.
"""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.cmd_invoice import invoice_payload
from sliphaven.cli.cmd_report_debt import late_fee_terms
from sliphaven.cli.kit import AppContext, MoneyParam, listing
from sliphaven.cli.params import EventDay
from sliphaven.domain.invoicing.late_fee import charge_late_fee, charge_overdue_late_fees
from sliphaven.domain.invoicing.reissue import reissue_invoice
from sliphaven.domain.invoicing.write_off_sweep import reverse_write_off
from sliphaven.errors import ValidationError
from sliphaven.money import Money
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.invoices import InvoiceRepository
from sliphaven.store.repositories.late_fees import LateFeeRepository


@click.command("write-off")
@click.argument("invoice_id")
@click.option("--amount", required=True, type=MoneyParam(), help="How much will not be collected.")
@click.option("--reason", required=True)
@click.option("--on", "written_on", default=None, type=EventDay(), help="Defaults to today.")
@click.option(
    "--reverse",
    "reverse",
    is_flag=True,
    help="Take the write-off back instead: the money is owed again.",
)
@click.pass_obj
def write_off(
    context: AppContext,
    invoice_id: str,
    amount: Money,
    reason: str,
    written_on: date | None,
    reverse: bool,
) -> None:
    """Give up on part of an invoice, or take that decision back.

    A write-off is a judgement that the money will never arrive. ``--reverse`` says the
    judgement was wrong: the invoice owes the amount again, the bad debt comes down, and the
    record keeps both the day the office gave up and the day it started chasing again.
    """
    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    if reverse:
        restored = reverse_write_off(
            context.connection,
            context.clock,
            invoice.id,
            amount,
            reason=reason,
            on=written_on or context.clock.today(),
            actor=context.require_actor(),
        )
        context.emit(
            invoice_payload(restored),
            f"{restored.number}: {amount} owed again; {restored.outstanding} outstanding",
        )
        return
    record = InvoiceRepository(context.connection, context.clock).write_off(
        invoice.id,
        amount,
        reason=reason,
        written_on=written_on or context.clock.today(),
        actor=context.require_actor(),
    )
    context.emit(
        invoice_payload(record),
        f"{record.number} written off by {amount}; {record.outstanding} still owed",
    )


@click.command("late-fee")
@click.argument("invoice_id", required=False)
@click.option(
    "--all-overdue",
    "all_overdue",
    is_flag=True,
    help="Charge every overdue invoice that has not been charged today.",
)
@click.option("--on", "on", default=None, type=EventDay(), help="Defaults to today.")
@click.option(
    "--rate-bps",
    "rate_bps",
    default=None,
    type=int,
    help="Annual rate in basis points; defaults to the marina's late_fee_bps.",
)
@click.option(
    "--grace-days",
    "grace_days",
    default=None,
    type=int,
    help="Days after issue before the invoice is late; defaults to the marina's grace_days.",
)
@click.option("--dry-run", is_flag=True, help="Work the fee out without charging it.")
@click.option(
    "--stop-after-days",
    "stop_after_days",
    default=None,
    type=click.IntRange(1, 3650),
    help="Refuse a fee once the invoice is that many days late.",
)
@click.pass_obj
def late_fee(
    context: AppContext,
    invoice_id: str | None,
    all_overdue: bool,
    on: date | None,
    rate_bps: int | None,
    grace_days: int | None,
    dry_run: bool,
    stop_after_days: int | None,
) -> None:
    """Charge a late fee on an invoice that is past its due date."""
    if all_overdue == (invoice_id is not None):
        raise ValidationError("pass an invoice, or --all-overdue, not both")
    if all_overdue:
        _charge_every_overdue(
            context,
            on=on,
            rate_bps=rate_bps,
            grace_days=grace_days,
            dry_run=dry_run,
            stop_after_days=stop_after_days,
        )
        return
    if invoice_id is None:  # the guard above already refused both-at-once
        raise ValidationError("pass an invoice, or --all-overdue, not both")
    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    charged_on = on or context.clock.today()
    rate, grace = late_fee_terms(context, rate_bps=rate_bps, grace_days=grace_days)
    fee = charge_late_fee(
        context.connection,
        context.clock,
        invoice.id,
        on=charged_on,
        grace_days=grace,
        rate_bps=rate,
        actor=context.require_actor(),
        dry_run=dry_run,
        stop_after_days=stop_after_days,
    )
    history = LateFeeRepository(context.connection, context.clock).for_invoice(invoice.id)
    context.emit(
        {
            "invoice": invoice.number,
            "charged_on": fee.charged_on.isoformat(),
            "due_on": fee.due_on.isoformat(),
            "days_late": fee.days_late,
            "rate_bps": fee.rate_bps,
            "amount_cents": fee.amount.cents,
            "dry_run": dry_run,
            "fees_charged": len(history),
        },
        f"{fee.invoice.number} is {fee.days_late} day(s) late: "
        + ("a fee of " if dry_run else "charged ")
        + f"{fee.amount}"
        + (" (dry run)" if dry_run else ""),
    )


@click.command("reissue")
@click.argument("invoice")
@click.option("--reason", required=True, help="Why the first one was voided.")
@click.option(
    "--draft", is_flag=True, help="Leave the replacement as a draft instead of issuing it."
)
@click.pass_obj
def reissue(context: AppContext, invoice: str, reason: str, draft: bool) -> None:
    """Raise a voided invoice again with the lines it carried.

    The replacement keeps the original's subject, period and lines at the amounts it charged, so a
    month raised twice does not quietly drop the power or pick up a newer tariff.
    """
    record = resolve.invoice(context.connection, context.clock, invoice)
    raised = reissue_invoice(
        context.connection,
        context.clock,
        record.id,
        reason=reason,
        actor=context.require_actor(),
        issue=not draft,
    )
    payload = invoice_payload(raised.replacement)
    payload.update(
        {
            "replaces": raised.original.number,
            "lines": raised.lines,
            "difference_cents": raised.replacement.total.cents - raised.original.total.cents,
            "issued": not draft,
        }
    )
    context.emit(
        payload,
        f"{raised.replacement.number} raises {raised.original.number} again: "
        f"{raised.lines} line(s), {raised.replacement.total}" + ("" if not draft else " (draft)"),
    )


def register(root: click.Group) -> None:
    """Attach the adjustment commands to the invoice group."""
    group = root.commands.get("invoice")
    if not isinstance(group, click.Group):
        raise RuntimeError("the invoice group has to be registered before its adjustments")
    from sliphaven.cli.cmd_invoice_credit import charge_reverse, credit
    from sliphaven.cli.cmd_invoice_waiver import waive_fee

    for command in (write_off, credit, charge_reverse, late_fee, waive_fee, reissue):
        group.add_command(command)


def _charge_every_overdue(
    context: AppContext,
    *,
    on: date | None,
    rate_bps: int | None,
    grace_days: int | None,
    dry_run: bool,
    stop_after_days: int | None,
) -> None:
    """One sweep over the overdue list, charging the fee on each invoice."""
    charged_on = on or context.clock.today()
    rate, grace = late_fee_terms(context, rate_bps=rate_bps, grace_days=grace_days)
    batch = charge_overdue_late_fees(
        context.connection,
        context.clock,
        on=charged_on,
        grace_days=grace,
        rate_bps=rate,
        actor=context.require_actor(),
        dry_run=dry_run,
        stop_after_days=stop_after_days,
    )
    body = listing(
        ["invoice", "days late", "amount"],
        [[fee.invoice.number, str(fee.days_late), str(fee.amount)] for fee in batch.charged],
        "no overdue invoice was waiting for a fee",
    )
    context.emit(
        {
            "charged_on": charged_on.isoformat(),
            "rate_bps": rate,
            "charged": [
                {
                    "invoice": fee.invoice.number,
                    "days_late": fee.days_late,
                    "amount_cents": fee.amount.cents,
                }
                for fee in batch.charged
            ],
            "already_charged": list(batch.already_charged),
            "up_to_date": list(batch.up_to_date),
            "on_plan": list(batch.on_plan),
            "too_old": list(batch.too_old),
            "total_cents": batch.total.cents,
            "dry_run": dry_run,
        },
        body
        + f"\n{len(batch.charged)} fee(s), {batch.total} in total"
        + (f"\n{len(batch.already_charged)} already charged today" if batch.already_charged else "")
        + (f"\n{len(batch.up_to_date)} with nothing further due" if batch.up_to_date else "")
        + ("\nnot charged (dry run)" if dry_run else ""),
    )
