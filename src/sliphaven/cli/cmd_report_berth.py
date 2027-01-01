"""One berth's account, read on its own."""

from __future__ import annotations

from datetime import date, timedelta

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.statement import contract_account
from sliphaven.periods import DateRange


@report.command("contract-account")
@click.argument("contract_id")
@click.option("--from", "start", required=True, type=DateParam(), help="First day, inclusive.")
@click.option("--to", "end", required=True, type=DateParam(), help="Last day, inclusive.")
@click.pass_obj
def contract_statement(context: AppContext, contract_id: str, start: date, end: date) -> None:
    """One berth's account: what it was billed, what was paid, what is held for it.

    An owner with two berths asks what each one costs, and an office closing a contract asks
    the same before handing a deposit back. The lines come from that contract's own invoices,
    so nothing from another berth appears.
    """
    found = contract_account(
        context.connection, context.clock, contract_id, DateRange(start, end + timedelta(days=1))
    )
    running = found.running_balances()
    body = (
        table(
            ["date", "reference", "what", "charge", "settled", "deposit", "balance"],
            [
                [
                    entry.on.isoformat(),
                    entry.reference,
                    entry.description,
                    str(entry.charge) if not entry.charge.is_zero else "",
                    str(entry.settled) if not entry.settled.is_zero else "",
                    str(entry.held) if not entry.held.is_zero else "",
                    str(balance),
                ]
                for entry, balance in zip(found.entries, running, strict=True)
            ],
        )
        if found.entries
        else "nothing moved on that contract in that window"
    )
    footer = (
        f"{found.owner_name} on {contract_id}: {found.opening} brought forward, "
        f"{found.charged} charged, {found.settled} settled, {found.closing} owed; "
        f"{found.deposit_held} on deposit"
    )
    context.emit(
        {
            "contract_id": contract_id,
            "owner": found.owner_name,
            "from": start.isoformat(),
            "to": end.isoformat(),
            "entries": [
                {
                    "on": entry.on.isoformat(),
                    "reference": entry.reference,
                    "description": entry.description,
                    "charge_cents": entry.charge.cents,
                    "settled_cents": entry.settled.cents,
                    "held_cents": entry.held.cents,
                    "balance_cents": balance.cents,
                }
                for entry, balance in zip(found.entries, running, strict=True)
            ],
            "opening_cents": found.opening.cents,
            "charged_cents": found.charged.cents,
            "settled_cents": found.settled.cents,
            "closing_cents": found.closing.cents,
            "deposit_held_cents": found.deposit_held.cents,
        },
        body + "\n" + footer,
    )
