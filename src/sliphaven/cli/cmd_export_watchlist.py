"""The watchlist as a sheet: who owes, how old it is, and whether they are answering."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.domain.reports.watchlist import build_watchlist


@export.command("watchlist")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def watchlist_export(context: AppContext, as_of: date | None, destination: str) -> None:
    """Write the accounts with money outstanding, oldest debt first.

    The season review works from this sheet: an owner three months behind and silent is a different
    decision from one with a plan in place, and the columns say which is which.
    """
    today = as_of or context.clock.today()
    found = build_watchlist(context.connection, on=today)
    rows = [
        [
            row.owner_name,
            str(row.owed),
            str(row.oldest_days),
            row.age_band,
            str(row.open_invoices),
            "yes" if row.on_plan else "no",
            str(row.disputing),
            "yes" if row.silent else "no",
            row.owner_id,
        ]
        for row in found.rows
    ]
    path = Path(destination)
    write_csv(
        path,
        [
            "owner",
            "owed",
            "oldest_days",
            "band",
            "open_invoices",
            "on_plan",
            "disputing",
            "silent",
            "id",
        ],
        rows,
    )
    context.emit(
        {
            "path": str(path),
            "accounts": len(rows),
            "owed_cents": found.owed.cents,
            "silent": len(found.silent),
        },
        f"{len(rows)} account(s) written to {path}; {found.owed} owed",
    )
