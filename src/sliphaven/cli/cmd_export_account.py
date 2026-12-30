"""One owner's account as a file the office can hand over."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.cmd_report_account import read_account
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.domain.reports.statement import owner_trend
from sliphaven.periods import month_bounds
from sliphaven.store.repositories import resolve


@export.command("account")
@click.argument("owner_reference")
@click.option("--from", "start", required=True, type=DateParam(), help="First day, inclusive.")
@click.option("--to", "end", required=True, type=DateParam(), help="Last day, inclusive.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def account_export(
    context: AppContext, owner_reference: str, start: date, end: date, destination: str
) -> None:
    """One owner's account as a file: every line with the running balance.

    An owner who asks for their account gets a spreadsheet, not a screenshot. The rows are
    the same ones ``report account`` prints, so the file and the screen cannot disagree.
    """

    found = read_account(context, owner_reference, start, end)
    balances = found.running_balances()
    rows = [
        [
            entry.on.isoformat(),
            entry.reference,
            entry.description,
            str(entry.charge) if not entry.charge.is_zero else "",
            str(entry.settled) if not entry.settled.is_zero else "",
            str(entry.held) if not entry.held.is_zero else "",
            str(balance),
        ]
        for entry, balance in zip(found.entries, balances, strict=True)
    ]
    rows.append(["", "", "brought forward", "", "", "", str(found.opening)])
    written = write_csv(
        Path(destination),
        ["date", "reference", "what", "charge", "settled", "deposit", "balance"],
        rows,
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "owner": found.owner_name,
            "closing_cents": found.closing.cents,
            "deposit_held_cents": found.deposit_held.cents,
        },
        f"{written} row(s) for {found.owner_name}, {found.closing} owed, written to {destination}",
    )


@export.command("owner-trend")
@click.argument("owner_reference")
@click.option(
    "--months",
    default=12,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the window covers, ending with this one.",
)
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def owner_trend_export(
    context: AppContext, owner_reference: str, months: int, destination: str
) -> None:
    """One owner's balance at each month end, as a file the office can hand over."""
    owner = resolve.owner(context.connection, context.clock, owner_reference)
    today = context.clock.today()
    series = owner_trend(
        context.connection,
        context.clock,
        owner.id,
        months=months,
        ending=month_bounds(today.year, today.month),
    )
    written = write_csv(
        Path(destination),
        ["month", "brought_forward", "charged", "settled", "owed", "deposit_held"],
        [
            [
                label,
                str(row.opening),
                str(row.charged),
                str(row.settled),
                str(row.closing),
                str(row.deposit_held),
            ]
            for label, row in series
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "owner": owner.name,
            "closing_cents": series[-1][1].closing.cents if series else 0,
        },
        f"{written} month(s) for {owner.name}, written to {destination}",
    )
