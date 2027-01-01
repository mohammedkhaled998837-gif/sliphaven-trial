"""Credit notes: money the marina decided it had charged too much of."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.cmd_invoice import invoice_payload
from sliphaven.cli.kit import AppContext, MoneyParam
from sliphaven.cli.params import EventDay
from sliphaven.domain.invoicing.charges import reverse_charge
from sliphaven.money import Money
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.credit_notes import CreditNoteRepository


@click.command("credit")
@click.option("--invoice", "invoice_id", required=True, help="Invoice id or number.")
@click.option("--amount", required=True, type=MoneyParam())
@click.option("--reason", required=True)
@click.option("--on", "issued_on", required=True, type=EventDay())
@click.pass_obj
def credit(
    context: AppContext,
    invoice_id: str,
    amount: Money,
    reason: str,
    issued_on: date,
) -> None:
    """Issue a credit note against an invoice that has already taken money."""
    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    note = CreditNoteRepository(context.connection, context.clock).issue(
        invoice_id=invoice.id,
        amount=amount,
        reason=reason,
        issued_on=issued_on,
        actor=context.require_actor(),
    )
    context.emit(
        {
            "id": note.id,
            "number": note.number,
            "invoice_id": note.invoice_id,
            "amount_cents": note.amount.cents,
            "reason": note.reason,
        },
        f"credit note {note.number} for {note.amount} issued",
    )


@click.command("charge-reverse")
@click.option("--invoice", "invoice_id", required=True, help="Invoice id or number.")
@click.option("--amount", required=True, type=MoneyParam())
@click.option("--reason", required=True, help="Why the charge is coming back off.")
@click.option("--on", "issued_on", required=True, type=EventDay())
@click.pass_obj
def charge_reverse(
    context: AppContext, invoice_id: str, amount: Money, reason: str, issued_on: date
) -> None:
    """Take a charge back off an invoice that has already gone out.

    A charge typed with the wrong amount or against the wrong berth has to be correctable, and
    the correction leaves a document behind: a credit note for the money with the reason on it.
    Nothing is deleted, because the bill the owner was sent said it.
    """
    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    updated = reverse_charge(
        context.connection,
        context.clock,
        invoice.id,
        amount,
        reason=reason,
        on=issued_on,
        actor=context.require_actor(),
    )
    context.emit(
        invoice_payload(updated),
        f"{updated.number}: {amount} charged back off; {updated.outstanding} still owed",
    )
