"""Days a berth stood empty, and what they were worth."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, listing, percent, period_from_options, period_options
from sliphaven.cli.report_group import report


@report.command("gaps")
@period_options
@click.option("--empty-only", is_flag=True, help="Only the berths that had empty days.")
@click.pass_obj
def gaps(
    context: AppContext,
    month: str | None,
    start: date | None,
    end: date | None,
    empty_only: bool,
) -> None:
    """Empty days per berth, and what they would have earned at the class tariff.

    Occupancy says how full the yard was. This says where the holes were: which berth, how many
    days between one boat and the next, and what those days were worth.
    """
    from sliphaven.domain.reports.gaps import build_gap_report

    period = period_from_options(month, start, end)
    found = build_gap_report(context.connection, context.clock, period)
    rows = found.worst if empty_only else found.rows
    body = listing(
        ["dock", "berth", "empty days", "open days", "gaps", "with a boat"],
        [
            [
                row.dock_code,
                row.berth_code,
                str(row.gap_days),
                str(row.open_days),
                str(row.gaps),
                percent(row.closed_share),
            ]
            for row in rows
        ],
        "every berth had a boat every day" if empty_only else "no berth is in service",
        footer=(
            f"{len(rows)} berth(s), {found.gap_days} empty berth-days, "
            f"{found.lost} at {found.daily_rate} a day"
        ),
    )
    context.emit(
        {
            "period": str(period),
            "gap_days": found.gap_days,
            "lost_cents": found.lost.cents,
            "daily_rate_cents": found.daily_rate.cents,
            "berths": [
                {
                    "berth": row.berth_code,
                    "dock": row.dock_code,
                    "gap_days": row.gap_days,
                    "open_days": row.open_days,
                    "gaps": row.gaps,
                    "closed_share": str(row.closed_share),
                }
                for row in rows
            ],
        },
        body,
    )
