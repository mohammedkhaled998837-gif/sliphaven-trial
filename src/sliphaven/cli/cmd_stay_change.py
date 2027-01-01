"""Changing a stay that is already booked: another berth, a later departure.

A booking is not frozen once it is made. The two commands here move a boat to a
different berth and keep it a few more nights, and both of them re-price and
re-check the booking rather than editing it in place. They live in their own
module so the module that creates and ends a stay stays readable.
"""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.cmd_stay import stay_payload
from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.domain.extension import extend_stay
from sliphaven.domain.move import move_stay
from sliphaven.domain.shortening import shorten_stay
from sliphaven.store.repositories import resolve


def register(root: click.Group) -> None:
    """Attach these commands to the stay group the other module created."""
    group = root.commands.get("stay")
    if not isinstance(group, click.Group):
        raise RuntimeError("the stay group has to be registered before its change commands")
    group.add_command(move)
    group.add_command(extend)
    group.add_command(shorten)


@click.command("move")
@click.argument("stay_id")
@click.option("--berth", "berth_id", required=True, help="Berth id or code.")
@click.option("--tide", default=0, show_default=True, type=int)
@click.pass_obj
def move(context: AppContext, stay_id: str, berth_id: str, tide: int) -> None:
    """Move a stay to another berth that fits and is free."""
    berth = resolve.berth(context.connection, context.clock, berth_id)
    record = move_stay(
        context.connection,
        context.clock,
        stay_id,
        berth.id,
        context.fit_policy,
        tide_mm=tide,
        actor=context.require_actor(),
    )
    context.emit(stay_payload(record), f"stay {record.id} moved to {berth.code}")


@click.command("extend")
@click.argument("stay_id")
@click.option(
    "--departure",
    "--to",
    "new_departure",
    required=True,
    type=DateParam(),
    help="New departure date.",
)
@click.option("--dry-run", is_flag=True, help="Quote the extra nights without moving the date.")
@click.pass_obj
def extend(context: AppContext, stay_id: str, new_departure: date, dry_run: bool) -> None:
    """Keep a boat a few more nights on the berth it is already on."""
    record = extend_stay(
        context.connection,
        context.clock,
        stay_id,
        new_departure,
        actor=context.actor,
        dry_run=dry_run,
    )
    body = table(
        ["charge", "description", "amount"],
        [[line.kind.value, line.description, str(line.amount)] for line in record.lines],
    )
    if not record.lines:
        body = "the minimum stay already covers these nights, so there is nothing to charge"
    context.emit(
        {
            "stay": record.stay.id,
            "berth": record.stay.berth_id,
            "departure": record.stay.period.end.isoformat(),
            "extension_from": record.extension.start.isoformat(),
            "nights": record.nights,
            "dry_run": dry_run,
            "total_cents": record.total.cents,
            "lines": [
                {
                    "kind": line.kind.value,
                    "description": line.description,
                    "amount_cents": line.amount.cents,
                }
                for line in record.lines
            ],
        },
        body
        + f"\n{record.nights} more night(s), {record.total}"
        + ("\nnot booked yet (dry run)" if dry_run else ""),
    )


@click.command("shorten")
@click.argument("stay_id")
@click.option(
    "--departure",
    "--to",
    "new_departure",
    required=True,
    type=DateParam(),
    help="New, earlier departure date.",
)
@click.option("--dry-run", is_flag=True, help="Quote the nights given up without moving the date.")
@click.pass_obj
def shorten(context: AppContext, stay_id: str, new_departure: date, dry_run: bool) -> None:
    """Let a boat leave sooner, and price the nights it gives up.

    A guest who takes three nights instead of five should not be billed for the two they never used,
    and the berth should be free from the morning they leave. The nights that fall away are priced
    at the plan the stay was booked on, and the answer says whether an invoice already went out for
    them, because that is the only case where money has to come back.
    """
    record = shorten_stay(
        context.connection,
        context.clock,
        stay_id,
        new_departure,
        actor=context.require_actor(),
        dry_run=dry_run,
    )
    body = table(
        ["charge", "description", "amount"],
        [[line.kind.value, line.description, str(line.amount)] for line in record.lines],
    )
    if not record.lines:
        body = "no nights were given up, so there is nothing to credit"
    context.emit(
        {
            "stay": record.stay.id,
            "berth": record.stay.berth_id,
            "departure": record.stay.period.end.isoformat(),
            "released_from": record.removed.start.isoformat(),
            "nights": record.nights,
            "dry_run": dry_run,
            "credit_cents": record.credit.cents,
            "billed": [invoice.number for invoice in record.billed],
            "needs_credit_note": record.needs_credit_note,
            "lines": [
                {
                    "kind": line.kind.value,
                    "description": line.description,
                    "amount_cents": line.amount.cents,
                }
                for line in record.lines
            ],
        },
        body
        + f"\n{record.nights} night(s) given up, {record.credit} to credit"
        + (
            "\nan invoice already covers them, raise a credit note"
            if record.needs_credit_note
            else ""
        )
        + ("\nnot booked yet (dry run)" if dry_run else ""),
    )
