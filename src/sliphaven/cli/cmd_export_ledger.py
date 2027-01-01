"""The ledger as a sheet: every posting, in the order the books were written."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.money import Money
from sliphaven.store.repositories.ledger import LedgerRepository


@export.command("ledger")
@click.option(
    "--since", "since", default=None, type=DateParam(), help="Only postings from this day."
)
@click.option(
    "--until", "until", default=None, type=DateParam(), help="Only postings up to this day."
)
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def ledger_export(
    context: AppContext, since: date | None, until: date | None, destination: str
) -> None:
    """Write every ledger posting in the window, with what it moved and what it was for.

    The accountant asks for the books, not for a summary of them: every debit and credit with the
    memo beside it, so the trial balance can be rebuilt from the file rather than trusted from a
    report.
    """
    entries = LedgerRepository(context.connection, context.clock).entries(since=since, until=until)
    rows = [
        [
            entry.posted_on or "unknown",
            entry.account,
            str(entry.debit) if not entry.debit.is_zero else "",
            str(entry.credit) if not entry.credit.is_zero else "",
            entry.memo,
            entry.group_id,
        ]
        for entry in entries
    ]
    path = Path(destination)
    write_csv(path, ["date", "account", "debit", "credit", "memo", "group"], rows)
    debits = Money.sum(entry.debit for entry in entries)
    credits = Money.sum(entry.credit for entry in entries)
    context.emit(
        {
            "path": str(path),
            "entries": len(rows),
            "debits_cents": debits.cents,
            "credits_cents": credits.cents,
            "balanced": debits == credits,
        },
        f"{len(rows)} posting(s) written to {path}; debits {debits}, credits {credits}",
    )
