"""The dockside work that is still open."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, listing
from sliphaven.cli.report_group import report


@report.command("backlog")
@click.option("--on", default=None, type=DateParam(), help="The day to read the backlog on.")
@click.option(
    "--late-only", is_flag=True, help="Only the jobs past the date they were promised for."
)
@click.pass_obj
def backlog(context: AppContext, on: date | None, late_only: bool) -> None:
    """Open work orders, oldest promise first, with what each is late by.

    `report maintenance` says what the work cost. This says what is still owed and how late it is,
    which is the list that decides whether a dock is ready for the season.
    """
    from sliphaven.domain.reports.backlog import build_backlog

    day = on if on is not None else context.clock.today()
    found = build_backlog(context.connection, on=day)
    rows = found.late if late_only else found.rows
    body = listing(
        ["where", "job", "opened", "due", "days open", "days late", "estimate"],
        [
            [
                row.where,
                row.summary,
                row.opened_on.isoformat(),
                row.due_on.isoformat() if row.due_on is not None else "-",
                str(row.age_days(day)),
                str(row.late_days(day)),
                str(row.estimate),
            ]
            for row in rows
        ],
        "no work is late" if late_only else "nothing is open",
        footer=(
            f"{len(rows)} open job(s), {found.committed} committed, "
            f"{len(found.late)} late, {len(found.unpriced)} unpriced, "
            f"oldest {found.oldest_days} days"
        ),
    )
    context.emit(
        {
            "on": day.isoformat(),
            "count": found.count,
            "late_count": len(found.late),
            "committed_cents": found.committed.cents,
            "unpriced_count": len(found.unpriced),
            "oldest_days": found.oldest_days,
            "jobs": [
                {
                    "id": row.id,
                    "where": row.where,
                    "summary": row.summary,
                    "opened_on": row.opened_on.isoformat(),
                    "due_on": row.due_on.isoformat() if row.due_on is not None else None,
                    "days_open": row.age_days(day),
                    "days_late": row.late_days(day),
                    "contractor": row.contractor,
                    "cost_cents": row.cost.cents,
                    "estimate_cents": row.estimate.cents,
                }
                for row in rows
            ],
        },
        body,
    )
