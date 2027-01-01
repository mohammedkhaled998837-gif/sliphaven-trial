"""Charging the shelf to a bill: stock off the shelf and its worth onto an invoice."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext
from sliphaven.cli.params import EventDay
from sliphaven.domain.store import UNIT_STEP, charge_stock_to_invoice
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.store_items import StoreItemRepository


def attach(invoices: click.Group) -> None:
    """Attach the shelf charge to the invoice group the other module created."""
    invoices.add_command(charge_store)


@click.command("charge-store")
@click.argument("invoice")
@click.argument("item_ref")
@click.option("--quantity", required=True, type=float)
@click.option("--on", "moved_on", default=None, type=EventDay(), help="Defaults to today.")
@click.option("--note", default="", help="What it was for.")
@click.pass_obj
def charge_store(
    context: AppContext,
    invoice: str,
    item_ref: str,
    quantity: float,
    moved_on: date | None,
    note: str,
) -> None:
    """Take stock off the shelf and put what it is worth on an invoice.

    The two halves go in one transaction: a charge on a bill for a fender still on the shelf is
    stock the yard has been paid for and still owns, and a fender off the shelf with no charge on it
    is money the office has given away.
    """
    record = resolve.invoice(context.connection, context.clock, invoice)
    line = StoreItemRepository(context.connection, context.clock).resolve(item_ref)
    done = charge_stock_to_invoice(
        context.connection,
        context.clock,
        record.id,
        line.id,
        on=moved_on or context.clock.today(),
        quantity_milli=round(quantity * UNIT_STEP),
        note=note,
        actor=context.require_actor(),
    )
    context.emit(
        {
            "invoice": done.added.invoice.number,
            "item": line.code,
            "quantity": quantity,
            "amount_cents": done.added.amount.cents,
            "total_cents": done.added.invoice.total.cents,
            "outstanding_cents": done.added.invoice.outstanding.cents,
            "on_hand": done.change.now_milli / UNIT_STEP,
        },
        f"{quantity:g} {line.unit} of {line.code} onto {done.added.invoice.number} "
        f"at {done.added.amount}; {done.change.now_milli / UNIT_STEP:g} left on the shelf",
    )
