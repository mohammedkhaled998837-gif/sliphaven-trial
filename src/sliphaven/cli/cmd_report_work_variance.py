"""What a job was quoted at beside what it cost."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import click

from sliphaven.cli.kit import AppContext, percent, period_from_options, period_options, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.work_variance import build_work_variance


@report.command("work-variance")
@period_options
@click.pass_obj
def work_variance(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """Jobs finished in a period, quoted at one figure and closed at another.

    The difference is the only measure of how good the quotes are: a season running over says the
    estimates are guesses rather than prices, and the per-contractor line says whose jobs they were.
    """
    period = period_from_options(month, start, end)
    found = build_work_variance(context.connection, period)
    body = (
        table(
            ["completed", "work order", "contractor", "summary", "quoted", "cost", "over"],
            [
                [
                    row.completed_on.isoformat(),
                    row.work_id,
                    row.contractor,
                    row.summary,
                    str(row.estimate),
                    str(row.cost),
                    str(row.variance),
                ]
                for row in found.rows
            ],
        )
        if found.rows
        else "no quoted job was finished in that window"
    )
    share = (
        Decimal(found.variance.cents) / Decimal(found.quoted.cents)
        if found.quoted.cents > 0
        else Decimal("0")
    )
    footer = (
        f"{found.count} quoted job(s): {found.quoted} quoted, {found.actual} paid,"
        f" {found.variance} over ({percent(share)})"
    )
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "count": found.count,
            "quoted_cents": found.quoted.cents,
            "actual_cents": found.actual.cents,
            "variance_cents": found.variance.cents,
            "over_count": len(found.over),
            "by_contractor_cents": {
                name: amount.cents for name, amount in found.by_contractor().items()
            },
            "jobs": [
                {
                    "work_order": row.work_id,
                    "summary": row.summary,
                    "contractor": row.contractor,
                    "completed_on": row.completed_on.isoformat(),
                    "estimate_cents": row.estimate.cents,
                    "cost_cents": row.cost.cents,
                    "variance_cents": row.variance.cents,
                }
                for row in found.rows
            ],
        },
        body + f"\n{footer}",
    )
