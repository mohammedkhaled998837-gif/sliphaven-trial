"""Who is due in over the next few days, and whether the gate can let them in."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.arrivals import build_arrival_report


@report.command("arrivals")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.option(
    "--days",
    default=14,
    show_default=True,
    type=click.IntRange(1, 120),
    help="How far ahead to look.",
)
@click.pass_obj
def arrivals(context: AppContext, as_of: date | None, days: int) -> None:
    """Boats due in inside the window, with the day their insurance runs out beside each.

    A boat arriving without cover in date is a conversation at the gate with the owner already on
    the pontoon, and the office can see it coming from a week out. The list is in arrival order,
    with the berth and the paper the gate will ask for.
    """
    today = as_of or context.clock.today()
    found = build_arrival_report(context.connection, on=today, window_days=days)
    body = (
        table(
            ["arrives", "boat", "owner", "berth", "kind", "insured until"],
            [
                [
                    row.arrives_on.isoformat(),
                    row.vessel_name,
                    row.owner_name,
                    row.berth_code,
                    row.kind,
                    "-" if row.insured_until is None else row.insured_until.isoformat(),
                ]
                for row in found.rows
            ],
        )
        if found.rows
        else "nothing is due in over that window"
    )
    if found.rows:
        body += f"\n{found.count} due in, {len(found.uncovered)} without cover for the day"
    context.emit(
        {
            "on": today.isoformat(),
            "window_days": days,
            "count": found.count,
            "uncovered": len(found.uncovered),
            "by_day": found.by_day(),
            "arrivals": [
                {
                    "kind": row.kind,
                    "reference": row.reference,
                    "arrives_on": row.arrives_on.isoformat(),
                    "owner": row.owner_id,
                    "owner_name": row.owner_name,
                    "vessel": row.vessel_id,
                    "vessel_name": row.vessel_name,
                    "berth_code": row.berth_code,
                    "insured_until": row.insured_until.isoformat() if row.insured_until else None,
                    "has_cover": row.has_cover,
                }
                for row in found.rows
            ],
        },
        body,
    )
