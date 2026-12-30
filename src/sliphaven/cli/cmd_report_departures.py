"""Who is leaving the yard in the next few days."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.departures import build_departure_report


@report.command("departures")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.option(
    "--days",
    default=14,
    show_default=True,
    type=click.IntRange(1, 120),
    help="How far ahead to look.",
)
@click.pass_obj
def departures(context: AppContext, as_of: date | None, days: int) -> None:
    """Boats leaving inside the window, with the balance still open on each.

    Read the meter, settle the bill, give the deposit back, hand over the papers: a departure is a
    list of things to do before the boat goes, and the office finds out it forgot one when the boat
    is two miles out. The list puts the day first, then the boat and what is still owed.
    """
    today = as_of or context.clock.today()
    found = build_departure_report(context.connection, on=today, window_days=days)
    body = (
        table(
            ["leaves", "boat", "owner", "berth", "kind", "owed"],
            [
                [
                    row.leaves_on.isoformat(),
                    row.vessel_name,
                    row.owner_name,
                    row.berth_code,
                    row.kind,
                    "-" if row.owed.is_zero else str(row.owed),
                ]
                for row in found.rows
            ],
        )
        if found.rows
        else "nothing is leaving the yard in that window"
    )
    if found.rows:
        body += (
            f"\n{found.count} leaving, {len(found.unsettled)} with money still open, "
            f"{found.owed} owed"
        )
    context.emit(
        {
            "on": today.isoformat(),
            "window_days": days,
            "count": found.count,
            "unsettled": len(found.unsettled),
            "owed_cents": found.owed.cents,
            "by_day": found.by_day(),
            "departures": [
                {
                    "kind": row.kind,
                    "reference": row.reference,
                    "leaves_on": row.leaves_on.isoformat(),
                    "owner": row.owner_id,
                    "owner_name": row.owner_name,
                    "vessel_name": row.vessel_name,
                    "berth_code": row.berth_code,
                    "owed_cents": row.owed.cents,
                    "invoiced_cents": row.invoiced.cents,
                }
                for row in found.rows
            ],
        },
        body,
    )
