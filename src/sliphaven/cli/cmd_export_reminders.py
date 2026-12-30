"""The chase log as a sheet: who was written to, when, and which letter it was."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.store.repositories.reminders import ReminderRepository, level_name


@export.command("reminders")
@click.option(
    "--since", "since", default=None, type=DateParam(), help="Only letters from this day."
)
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def reminders_export(context: AppContext, since: date | None, destination: str) -> None:
    """Write every reminder the office sent, newest first, with the step it was.

    The log is what answers "we wrote to you three times": the day, the channel, the letter and the
    line the office wrote on it, in one file the office can hand over.
    """
    found = ReminderRepository(context.connection, context.clock).all_reminders(since=since)
    rows = [
        [
            reminder.sent_on.isoformat(),
            number,
            level_name(reminder.level),
            reminder.channel,
            reminder.note,
        ]
        for reminder, number in found
    ]
    path = Path(destination)
    write_csv(path, ["sent_on", "invoice", "step", "channel", "note"], rows)
    by_channel: dict[str, int] = {}
    for reminder, _number in found:
        by_channel[reminder.channel] = by_channel.get(reminder.channel, 0) + 1
    context.emit(
        {
            "path": str(path),
            "reminders": len(rows),
            "by_channel": dict(sorted(by_channel.items())),
        },
        f"{len(rows)} reminder(s) written to {path}",
    )
