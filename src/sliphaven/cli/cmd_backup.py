"""A copy of the book that is worth keeping."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_marina import marina
from sliphaven.cli.kit import AppContext, field_table


@marina.command("backup")
@click.argument("destination", type=click.Path(path_type=str))
@click.pass_obj
def backup(context: AppContext, destination: str) -> None:
    """Write a consistent snapshot of the book and prove it opens.

    Copying the database file while the tool runs is how an office ends up with half a book. This
    asks SQLite for a snapshot, checks the copy's integrity, its schema and its row counts, and
    refuses to overwrite anything already at the path.
    """
    from sliphaven.domain.backup import take_backup

    found = take_backup(context.connection, Path(destination))
    body = field_table(
        [
            ("written to", str(found.path)),
            ("size", f"{found.bytes} bytes"),
            ("schema", str(found.schema_version)),
            ("rows", str(found.total_rows)),
            *[(table, str(count)) for table, count in found.rows.items()],
        ]
    )
    context.emit(
        {
            "path": str(found.path),
            "bytes": found.bytes,
            "schema_version": found.schema_version,
            "rows": found.rows,
            "total_rows": found.total_rows,
        },
        body,
    )
