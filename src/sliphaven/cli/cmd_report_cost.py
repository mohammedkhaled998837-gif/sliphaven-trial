"""What each berth earned against what it cost to keep."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, listing, percent, period_from_options, period_options
from sliphaven.cli.report_group import report


@report.command("cost-per-berth")
@period_options
@click.option(
    "--losing-only", is_flag=True, help="Only the berths whose work cost more than they billed."
)
@click.pass_obj
def cost_per_berth(
    context: AppContext,
    month: str | None,
    start: date | None,
    end: date | None,
    losing_only: bool,
) -> None:
    """Revenue per berth against the repair money spent on it.

    Revenue says which berth is worth having; repair money says which one is eating the season.
    Read together they answer whether a berth is worth a winter of work.
    """
    from sliphaven.domain.reports.cost_per_berth import build_cost_report

    period = period_from_options(month, start, end)
    found = build_cost_report(context.connection, period)
    rows = found.losing if losing_only else found.rows
    body = listing(
        ["dock", "berth", "billed", "jobs", "cost", "net", "cost share"],
        [
            [
                row.dock_code,
                row.berth_code,
                str(row.billed),
                str(row.jobs),
                str(row.cost),
                str(row.net),
                percent(row.cost_share),
            ]
            for row in rows
        ],
        "no berth cost more than it billed" if losing_only else "no berth is in the yard",
        footer=(
            f"{len(rows)} berth(s), {found.billed} billed, {found.cost} spent, "
            f"{len(found.losing)} losing"
        ),
    )
    context.emit(
        {
            "period": str(period),
            "billed_cents": found.billed.cents,
            "cost_cents": found.cost.cents,
            "net_cents": found.net.cents,
            "losing_count": len(found.losing),
            "berths": [
                {
                    "berth": row.berth_code,
                    "dock": row.dock_code,
                    "billed_cents": row.billed.cents,
                    "cost_cents": row.cost.cents,
                    "jobs": row.jobs,
                    "net_cents": row.net.cents,
                    "cost_share": str(row.cost_share),
                }
                for row in rows
            ],
        },
        body,
    )
