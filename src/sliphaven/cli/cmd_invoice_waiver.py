"""Waiving a late fee the office decided not to charge after all."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.cmd_invoice import invoice_payload
from sliphaven.cli.kit import AppContext, MoneyParam
from sliphaven.cli.params import EventDay
from sliphaven.domain.invoicing.late_fee import waive_late_fee
from sliphaven.money import Money
from sliphaven.store.repositories import resolve


@click.command("waive-fee")
@click.option("--invoice", "invoice_id", required=True, help="Invoice id or number.")
@click.option("--amount", required=True, type=MoneyParam())
@click.option("--reason", required=True, help="Why the fee is being given back.")
@click.option("--on", "on", default=None, type=EventDay(), help="Defaults to today.")
@click.pass_obj
def waive_fee(
    context: AppContext, invoice_id: str, amount: Money, reason: str, on: date | None
) -> None:
    """Waive part of the late fees on an invoice, with the reason on the record.

    A fee is charged by arithmetic and waived by judgement. The waiver is written on the fee
    itself so the next sweep cannot charge the same money again, and it is paid for with a
    credit note so the invoice owes less and the revenue reverses.
    """
    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    updated = waive_late_fee(
        context.connection,
        context.clock,
        invoice.id,
        amount,
        reason=reason,
        on=on or context.clock.today(),
        actor=context.require_actor(),
    )
    context.emit(
        invoice_payload(updated),
        f"{updated.number}: {amount} of late fees waived; {updated.outstanding} still owed",
    )
