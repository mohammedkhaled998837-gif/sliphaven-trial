"""The two commands that put an invoice under dispute and take it back out.

They sit beside the other invoice adjustments rather than inside them because the
invoice commands are split by family: writing money off, crediting it and charging
a fee are one family, and a dispute is a different state of the bill.
"""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, MoneyParam, listing, table
from sliphaven.cli.params import EventDay
from sliphaven.domain.disputes import dispute_invoice, lift_dispute
from sliphaven.domain.invoicing.charges import MANUAL_KINDS, add_charge
from sliphaven.domain.invoicing.write_off_sweep import (
    write_off_stale as write_off_stale_invoices,
)
from sliphaven.money import Money
from sliphaven.spec.enums import ChargeKind
from sliphaven.store.repositories import resolve


@click.command("dispute")
@click.argument("invoice_id")
@click.option("--reason", required=True, help="What the owner says is wrong.")
@click.option("--on", "on_day", default=None, type=EventDay(), help="The day it was raised.")
@click.pass_obj
def dispute(context: AppContext, invoice_id: str, reason: str, on_day: date | None) -> None:
    """Stop the fees and the chasing on an invoice the owner is querying.

    The bill stands. What stops is the late fee and the reminders, because charging
    a penalty for not paying something the office is already looking into is the
    mistake an owner remembers. ``invoice resolve`` puts it back.
    """
    found = dispute_invoice(
        context.connection,
        context.clock,
        resolve.invoice(context.connection, context.clock, invoice_id).id,
        reason=reason,
        on=on_day or context.clock.today(),
        actor=context.require_actor(),
    )
    context.emit(
        {
            "invoice": found.invoice.number,
            "disputed_on": found.on.isoformat(),
            "reason": found.reason,
            "outstanding_cents": found.invoice.outstanding.cents,
        },
        f"{found.invoice.number} is under dispute from {found.on}: {found.reason}",
    )


@click.command("resolve")
@click.argument("invoice_id")
@click.option("--note", default="", help="What the office found, in a line.")
@click.option("--on", "on_day", default=None, type=EventDay(), help="The day it was answered.")
@click.pass_obj
def resolve_dispute(context: AppContext, invoice_id: str, note: str, on_day: date | None) -> None:
    """Lift a dispute: the invoice is an ordinary debt again.

    The answer is kept with the day it was given, because the next time this bill is queried
    the office should not have to work it out again.
    """
    found = lift_dispute(
        context.connection,
        context.clock,
        resolve.invoice(context.connection, context.clock, invoice_id).id,
        actor=context.require_actor(),
        resolution=note,
        on=on_day,
    )
    context.emit(
        {
            "invoice": found.invoice.number,
            "reason": found.reason,
            "resolution": found.invoice.dispute_resolution,
            "lifted_on": found.invoice.dispute_lifted_on.isoformat()
            if found.invoice.dispute_lifted_on
            else None,
            "outstanding_cents": found.invoice.outstanding.cents,
        },
        f"{found.invoice.number} is no longer disputed; {found.invoice.outstanding} is owed",
    )


def register(root: click.Group) -> None:
    """Attach the dispute commands to the invoice group."""
    group = root.commands.get("invoice")
    if not isinstance(group, click.Group):
        raise RuntimeError("the invoice group has to be registered before its disputes")
    for command in (dispute, resolve_dispute, write_off_stale, charge, charges):
        group.add_command(command)


@click.command("write-off-stale")
@click.option(
    "--older-than",
    "older_than",
    required=True,
    type=click.IntRange(1, 3650),
    help="How many days the money has to have been owed.",
)
@click.option("--reason", required=True, help="Why the marina is giving up on it.")
@click.option("--on", "on_day", default=None, type=EventDay(), help="Defaults to today.")
@click.option("--dry-run", is_flag=True, help="List what would be written off; write nothing.")
@click.pass_obj
def write_off_stale(
    context: AppContext,
    older_than: int,
    reason: str,
    on_day: date | None,
    dry_run: bool,
) -> None:
    """Write off the whole book's debt older than a number of days, in one pass.

    One decision instead of one per invoice: money owed for a year is not arriving
    next month, and carrying it as a receivable makes every report about the marina
    a little less true. An invoice under dispute is left alone, because that one is
    a question rather than a debt.
    """
    sweep = write_off_stale_invoices(
        context.connection,
        context.clock,
        older_than_days=older_than,
        reason=reason,
        on=on_day or context.clock.today(),
        actor=context.require_actor(),
        dry_run=dry_run,
    )
    body = listing(
        ["invoice", "written off"],
        [[plan.invoice.number, str(plan.amount)] for plan in sweep.written],
        "no invoice is old enough to write off at that age",
    )
    context.emit(
        {
            "older_than_days": older_than,
            "invoices": [
                {"number": plan.invoice.number, "written_off_cents": plan.amount.cents}
                for plan in sweep.written
            ],
            "total_cents": sweep.total.cents,
            "too_recent": list(sweep.too_recent),
            "disputed": list(sweep.disputed),
            "dry_run": dry_run,
        },
        body
        + f"\n{sweep.count} invoice(s), {sweep.total} in total"
        + (f"\n{len(sweep.disputed)} left under dispute" if sweep.disputed else "")
        + ("\nnot written off (dry run)" if dry_run else ""),
    )


@click.command("charge")
@click.option("--invoice", "invoice_id", required=True, help="Invoice id or number.")
@click.option(
    "--kind",
    required=True,
    type=click.Choice([item.value for item in MANUAL_KINDS]),
    help="What the charge is for.",
)
@click.option("--description", required=True, help="What it was, in a line.")
@click.option("--amount", required=True, type=MoneyParam(), help="How much it comes to.")
@click.option("--on", "on_day", default=None, type=EventDay(), help="Defaults to today.")
@click.pass_obj
def charge(
    context: AppContext,
    invoice_id: str,
    kind: str,
    description: str,
    amount: Money,
    on_day: date | None,
) -> None:
    """Put a charge the tariff does not cover on an invoice that has gone out.

    A broken cleat, a lost key, a night in a berth the boat was not booked into: the
    money belongs on the bill it is for, with a description on the line and the right
    revenue account behind it, so a report can say what the marina earned.
    """
    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    added = add_charge(
        context.connection,
        context.clock,
        invoice.id,
        kind=ChargeKind.parse(kind),
        description=description,
        amount=amount,
        on=on_day or context.clock.today(),
        actor=context.require_actor(),
    )
    context.emit(
        {
            "invoice": added.invoice.number,
            "kind": added.kind.value,
            "description": added.description,
            "amount_cents": added.amount.cents,
            "total_cents": added.invoice.total.cents,
            "outstanding_cents": added.invoice.outstanding.cents,
        },
        f"{added.amount} of {added.kind.value} added to {added.invoice.number}; "
        f"{added.invoice.outstanding} is now owed",
    )


@click.command("charges")
@click.option("--from-file", "source", required=True, type=click.Path(exists=True, path_type=str))
@click.option("--on", "on_day", default=None, type=EventDay(), help="Defaults to today.")
@click.option("--dry-run", is_flag=True, help="Check the sheet and say what it would charge.")
@click.pass_obj
def charges(context: AppContext, source: str, on_day: date | None, dry_run: bool) -> None:
    """Apply a sheet of charges to a month of invoices, or none of them.

    A storm damages a dozen berths and the office types the same charge a dozen times. The sheet is
    read and checked whole first, and a row that does not make sense refuses the file rather than
    leaving half of it applied.
    """
    from pathlib import Path

    from sliphaven.domain.bulk_charges import apply_charges, parse_charge_sheet
    from sliphaven.domain.importing.csv_files import read_sheet

    rows = parse_charge_sheet(read_sheet(Path(source)))
    result = apply_charges(
        context.connection,
        context.clock,
        rows,
        actor=context.require_actor(),
        on=on_day or context.clock.today(),
        dry_run=dry_run,
    )
    body = table(
        ["line", "invoice", "kind", "description", "amount"],
        [
            [str(row.line), row.invoice, row.kind.value, row.description, str(row.amount)]
            for row in result.applied
        ],
    )
    context.emit(
        {
            "dry_run": result.dry_run,
            "count": result.count,
            "total_cents": result.total.cents,
            "charges": [
                {
                    "line": row.line,
                    "invoice": row.invoice,
                    "kind": row.kind.value,
                    "description": row.description,
                    "amount_cents": row.amount.cents,
                }
                for row in result.applied
            ],
        },
        body
        + (
            f"\n{result.count} charge(s), {result.total} in total, nothing written (dry run)"
            if result.dry_run
            else f"\n{result.count} charge(s), {result.total} in total, applied"
        ),
    )
