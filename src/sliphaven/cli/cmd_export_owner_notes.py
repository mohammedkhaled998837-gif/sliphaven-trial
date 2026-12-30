"""The notes sheet: everything the office was told, for whoever takes the desk over."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.domain.reports.owner_notes import build_follow_ups
from sliphaven.store.repositories.owner_notes import OwnerNoteRepository


@export.command("owner-notes")
@click.option("--since", "since", default=None, type=DateParam(), help="Only notes from this day.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def owner_notes_export(context: AppContext, since: date | None, destination: str) -> None:
    """Write every note on file, newest first, with the account each one belongs to.

    A handover is the week this sheet matters: what was promised, who complained, and which address
    changed, in one file the next person can read before they answer the phone.
    """
    found = OwnerNoteRepository(context.connection, context.clock).all_notes(since=since)
    rows = [[item.noted_on.isoformat(), name, item.author, item.body] for item, name in found]
    path = Path(destination)
    write_csv(path, ["noted_on", "owner", "author", "note"], rows)
    context.emit(
        {
            "path": str(path),
            "notes": len(rows),
            "since": since.isoformat() if since else None,
        },
        f"{len(rows)} note(s) written to {path}",
    )


@export.command("follow-ups")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.option(
    "--within",
    default=0,
    show_default=True,
    type=click.IntRange(min=0),
    help="Include the promises coming in the next few days.",
)
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def follow_ups_export(
    context: AppContext, as_of: date | None, within: int, destination: str
) -> None:
    """Write every promise waiting on the desk, with how late it is.

    The sheet the desk works through on a Monday: what was promised, to which account, and how long
    ago. A promise that has been late for a month is a phone call somebody has to make before the
    owner makes it for them.
    """
    found = build_follow_ups(context.connection, on=as_of or context.clock.today(), within=within)
    rows = [
        [
            row.due_on.isoformat(),
            str(row.days_late),
            row.owner_name,
            row.body,
            row.note_id,
        ]
        for row in found.rows
    ]
    path = Path(destination)
    write_csv(path, ["due_on", "days_late", "owner", "promised", "id"], rows)
    context.emit(
        {
            "path": str(path),
            "count": found.count,
            "late": found.late,
            "oldest_days": found.worst,
        },
        f"{found.count} promise(s) written to {path}; {found.late} past their day",
    )
