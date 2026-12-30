"""What the database file holds, and how much of it is space nothing is using."""

from __future__ import annotations

import click

from sliphaven.cli.kit import AppContext, table
from sliphaven.domain.inventory import BUSIEST, compact, database_size, table_counts


def register(root: click.Group) -> None:
    """Attach the inventory commands to the db group the other module created."""
    group = root.commands.get("db")
    if not isinstance(group, click.Group):
        raise RuntimeError("the db group has to be registered before its inventory commands")
    group.add_command(size)
    group.add_command(tables)
    group.add_command(compact_command)


def _megabytes(count: int) -> str:
    return f"{count / (1024 * 1024):.1f} MB"


@click.command("size")
@click.pass_obj
def size(context: AppContext) -> None:
    """How big the file is, how much of it holds nothing, and whether compacting is worth it."""
    found = database_size(context.connection, context.settings.db_path)
    body = (
        f"{found.path}: {_megabytes(found.bytes_on_disk)} on disk, "
        f"{found.page_count} page(s) of {found.page_size} bytes, "
        f"{found.free_pages} free ({found.free_share:.1%})"
    )
    context.emit(
        {
            "path": found.path,
            "bytes": found.bytes_on_disk,
            "used_bytes": found.used_bytes,
            "wasted_bytes": found.wasted_bytes,
            "page_size": found.page_size,
            "page_count": found.page_count,
            "free_pages": found.free_pages,
            "free_share": found.free_share,
            "worth_compacting": found.worth_compacting,
        },
        body,
    )


@click.command("tables")
@click.option("--limit", default=20, show_default=True, type=click.IntRange(1, 200))
@click.pass_obj
def tables(context: AppContext, limit: int) -> None:
    """How many rows each table holds, largest first, with the busy ones called out.

    Before a backup window is booked somebody asks why the file is large. The answer is usually one
    of a handful of tables: meter readings, the audit trail, or the invoices a season left behind.
    """
    counts = table_counts(context.connection)
    shown = counts[:limit]
    body = table(
        ["table", "rows", "busiest"],
        [
            [count.table, str(count.rows), "yes" if count.table in BUSIEST else ""]
            for count in shown
        ],
    )
    context.emit(
        {
            "tables": [{"table": count.table, "rows": count.rows} for count in shown],
            "total_rows": sum(count.rows for count in counts),
            "tables_counted": len(counts),
        },
        body,
    )


@click.command("compact")
@click.option("--force", is_flag=True, help="Rewrite the file even when almost nothing is free.")
@click.pass_obj
def compact_command(context: AppContext, force: bool) -> None:
    """Give the free pages back to the filesystem.

    A season of imports, readings and corrections leaves pages behind that hold nothing. Compacting
    rewrites the file without them, which is the difference between a backup that fits its window
    and one that does not. A file with almost nothing free is left alone unless --force says so.
    """
    result = compact(context.connection, context.settings.db_path, force=force)
    reclaimed = result.reclaimed_bytes
    if reclaimed == 0 and result.before.page_count == result.after.page_count:
        body = (
            f"{result.before.path} has {result.before.free_share:.1%} free pages; "
            "nothing worth rewriting"
        )
    else:
        body = (
            f"compacted: {_megabytes(result.before.bytes_on_disk)} to "
            f"{_megabytes(result.after.bytes_on_disk)}, {_megabytes(reclaimed)} given back"
        )
    context.emit(
        {
            "path": result.before.path,
            "before_bytes": result.before.bytes_on_disk,
            "after_bytes": result.after.bytes_on_disk,
            "reclaimed_bytes": reclaimed,
            "free_pages_before": result.before.free_pages,
            "free_pages_after": result.after.free_pages,
        },
        body,
    )
