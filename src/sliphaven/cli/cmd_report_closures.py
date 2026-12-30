"""Closures that are still ahead, and the bookings they will walk into."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.closures import build_closures_ahead


@report.command("closures-ahead")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def closures_ahead(context: AppContext, start: date, end: date) -> None:
    """The closures starting in a window, with the boats already booked onto them.

    A closure is written down when the job is booked, usually weeks before the crane arrives, and
    by then the berth is sold, sometimes several times over. The number that matters is not the days
    closed but the boats that will have nowhere to be, so every closure comes with the bookings it
    overlaps and the ones with somebody on them are marked.
    """
    found = build_closures_ahead(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["starts", "until", "where", "days", "berths", "booked", "why"],
            [
                [
                    row.starts.isoformat(),
                    row.closure.period.end.isoformat(),
                    row.where,
                    str(row.days),
                    str(row.berths),
                    str(row.booked) + (" (move them)" if row.booked else ""),
                    row.closure.reason,
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} closure(s) over {found.days} day(s),"
        f" {found.booked} booking(s) to move"
        if found.rows
        else f"nothing is closed between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": found.count,
            "days": found.days,
            "booked": found.booked,
            "closures": [
                {
                    "id": row.closure.id,
                    "where": row.where,
                    "starts": row.starts.isoformat(),
                    "until": row.closure.period.end.isoformat(),
                    "days": row.days,
                    "berths": row.berths,
                    "berth_days": row.berth_days,
                    "booked": row.booked,
                    "reason": row.closure.reason,
                }
                for row in found.rows
            ],
        },
        body,
    )
