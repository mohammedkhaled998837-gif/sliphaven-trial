"""The duplicate-owner sheet: the pairs worth folding before the season starts."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext
from sliphaven.domain.reports.duplicates import find_duplicates
from sliphaven.store.repositories.owners import OwnerRepository


@export.command("duplicates")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def duplicates_export(context: AppContext, destination: str) -> None:
    """Write every pair of owner records that may be one person, strongest evidence first.

    The sheet is what the office works through before statements go out: fold the real pairs with
    `owner merge`, leave the rest, and no owner ends up with two balances and half the reminders.
    """
    owners = OwnerRepository(context.connection, context.clock).list_all()
    pairs = find_duplicates(context.connection, owners)
    rows = [
        [pair.first.name, pair.first.id, pair.second.name, pair.second.id, pair.reason]
        for pair in pairs
    ]
    path = Path(destination)
    write_csv(path, ["first", "first_id", "second", "second_id", "reason"], rows)
    context.emit(
        {
            "path": str(path),
            "pairs": len(rows),
            "strong": sum(1 for pair in pairs if pair.weight >= 3),
        },
        f"{len(rows)} pair(s) written to {path}",
    )
