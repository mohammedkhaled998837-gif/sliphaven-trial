"""Changing a season that is already running: another berth, an earlier end.

A seasonal contract can be moved to a berth that suits the boat better, and it can
end before the season does. Both re-price what is left and say whether an invoice
that has already gone out needs a credit note, so they sit together, apart from
the commands that open and close a contract.
"""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.cmd_contract import contract_payload
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.domain.move import move_contract
from sliphaven.domain.termination import shorten_contract
from sliphaven.store.repositories import resolve


def register(root: click.Group) -> None:
    """Attach the two change commands to the contract group."""
    group = root.commands.get("contract")
    if not isinstance(group, click.Group):
        raise RuntimeError("the contract group has to be registered before its change commands")
    group.add_command(shorten)
    group.add_command(move)


@click.command("shorten")
@click.argument("contract_id")
@click.option("--end", "new_end", required=True, type=DateParam())
@click.option("--dry-run", is_flag=True, help="Value the days given up without moving the end.")
@click.pass_obj
def shorten(context: AppContext, contract_id: str, new_end: date, dry_run: bool) -> None:
    """End a season early and value the days it gives up."""
    record = shorten_contract(
        context.connection,
        context.clock,
        contract_id,
        new_end,
        actor=context.require_actor(),
        dry_run=dry_run,
    )
    payload = contract_payload(record.contract)
    payload.update(
        {
            "removed_from": record.removed.start.isoformat(),
            "removed_to": record.removed.end.isoformat(),
            "credit_cents": record.credit.cents,
            "needs_credit_note": record.needs_credit_note,
            "billed": [invoice.number for invoice in record.billed],
            "dry_run": dry_run,
        }
    )
    lines = [
        f"contract {record.contract.id} "
        + ("would end" if dry_run else "now ends")
        + f" {record.contract.period.end}",
        f"{record.removed.days} day(s) given up, worth {record.credit}",
    ]
    if record.needs_credit_note:
        lines.append(
            "already invoiced ("
            + ", ".join(invoice.number for invoice in record.billed)
            + "): raise a credit note for it"
        )
    if dry_run:
        lines.append("not changed yet (dry run)")
    context.emit(payload, "\n".join(lines))


@click.command("move")
@click.argument("contract_id")
@click.option("--berth", "berth_id", required=True, help="Berth id or code.")
@click.option("--tide", default=0, show_default=True, type=int)
@click.pass_obj
def move(context: AppContext, contract_id: str, berth_id: str, tide: int) -> None:
    """Move a contract to another berth that fits and is free."""
    berth = resolve.berth(context.connection, context.clock, berth_id)
    record = move_contract(
        context.connection,
        context.clock,
        contract_id,
        berth.id,
        context.fit_policy,
        tide_mm=tide,
        actor=context.require_actor(),
    )
    context.emit(contract_payload(record), f"contract {record.id} moved to {berth.code}")
