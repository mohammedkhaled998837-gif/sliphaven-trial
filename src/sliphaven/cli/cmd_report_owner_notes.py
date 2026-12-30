"""What the office was told lately, across every account."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.owner_notes import build_follow_ups, build_notes_briefing


@report.command("owner-notes")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.option(
    "--days", default=14, show_default=True, type=click.IntRange(1, 365), help="How far back."
)
@click.pass_obj
def owner_notes(context: AppContext, as_of: date | None, days: int) -> None:
    """Notes written against any owner in the last few days, newest first.

    A note is written for whoever opens the account next, but read together they are the week's
    briefing: what owners asked for, who was promised what, and which complaint came up twice.
    """
    found = build_notes_briefing(context.connection, on=as_of or context.clock.today(), days=days)
    body = (
        table(
            ["when", "owner", "who", "note"],
            [
                [row.noted_on.isoformat(), row.owner_name, row.author, row.body]
                for row in found.rows
            ],
        )
        if found.rows
        else "nothing was written about any owner in that window"
    )
    context.emit(
        {
            "since": found.since.isoformat(),
            "count": found.count,
            "by_owner": found.by_owner(),
            "notes": [
                {
                    "id": row.note_id,
                    "owner": row.owner_id,
                    "owner_name": row.owner_name,
                    "noted_on": row.noted_on.isoformat(),
                    "author": row.author,
                    "body": row.body,
                    "pinned": row.pinned,
                }
                for row in found.rows
            ],
        },
        body,
    )


@report.command("follow-ups")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.option(
    "--within",
    default=0,
    show_default=True,
    type=click.IntRange(min=0),
    help="Include the promises coming in the next few days.",
)
@click.pass_obj
def follow_ups(context: AppContext, as_of: date | None, within: int) -> None:
    """Everything the office said it would come back to, oldest first, with how late it is.

    A note with a day on it is a promise the office made itself, and a promise nobody counts is one
    nobody keeps. Two follow-ups a day late is a yard that is busy; eleven a month late is a yard
    where notes go to be forgotten, and the lateness column is what tells the two apart.
    """
    found = build_follow_ups(context.connection, on=as_of or context.clock.today(), within=within)
    body = (
        table(
            ["due", "late", "owner", "what was promised"],
            [
                [
                    row.due_on.isoformat(),
                    "today" if not row.late else f"{row.days_late}d",
                    row.owner_name,
                    row.body,
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} promise(s) on {found.owners} account(s), {found.late} past their day,"
        f" the oldest {found.worst} day(s)"
        if found.rows
        else "nothing is waiting to be followed up"
    )
    context.emit(
        {
            "on": found.on.isoformat(),
            "within_days": found.within,
            "count": found.count,
            "late": found.late,
            "owners": found.owners,
            "oldest_days": found.worst,
            "follow_ups": [
                {
                    "id": row.note_id,
                    "owner": row.owner_id,
                    "owner_name": row.owner_name,
                    "due_on": row.due_on.isoformat(),
                    "days_late": row.days_late,
                    "body": row.body,
                }
                for row in found.rows
            ],
        },
        body,
    )
