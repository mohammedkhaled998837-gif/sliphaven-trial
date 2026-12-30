"""The owner list as a sheet: the mailing list the season letter goes out from."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext
from sliphaven.store.repositories.owners import OwnerRepository


@export.command("owners")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def owners_export(context: AppContext, destination: str) -> None:
    """Write every owner on file with the details the office writes to.

    The season letter, the rate change, the notice about the pontoon works: all of them go out from
    a list like this one. Owners folded into another record are left off, because writing to a
    duplicate sends the same letter twice to the same person.
    """
    records = OwnerRepository(context.connection, context.clock).list_all()
    rows = [
        [
            owner.name,
            owner.email or "",
            owner.phone or "",
            owner.billing_address or "",
            owner.tax_id or "",
            owner.id,
        ]
        for owner in records
    ]
    path = Path(destination)
    write_csv(
        path,
        ["name", "email", "phone", "billing_address", "tax_id", "id"],
        rows,
    )
    context.emit(
        {"path": str(path), "owners": len(rows)},
        f"{len(rows)} owner(s) written to {path}",
    )
