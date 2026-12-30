"""The jobs nobody billed, as the sheet the office works through."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, DateParam
from sliphaven.domain.reports.unbilled_work import build_unbilled_work
from sliphaven.domain.reports.work_variance import build_work_variance


@export.command("unbilled-work")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def unbilled_work_export(context: AppContext, as_of: date | None, destination: str) -> None:
    """Write the finished jobs that no invoice has been charged for.

    The sheet is what the office works through when the month's money is counted: one row per job,
    the day it finished, who did it, where and what it cost the marina.
    """
    found = build_unbilled_work(context.connection, as_of=as_of or context.clock.today())
    written = write_csv(
        Path(destination),
        ["work_order", "completed", "where", "summary", "contractor", "cost"],
        [
            [
                row.work_id,
                row.completed_on.isoformat(),
                row.where,
                row.summary,
                row.contractor,
                str(row.cost),
            ]
            for row in found.rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "as_of": found.as_of.isoformat(),
            "total_cents": found.total.cents,
        },
        f"{written} unbilled job(s), {found.total} at stake, written to {destination}",
    )


@export.command("work-variance")
@click.option("--month", default=None, help="Month to export, as YYYY-MM. Defaults to this one.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def work_variance_export(context: AppContext, month: str | None, destination: str) -> None:
    """Write the jobs finished in a month beside what they were quoted at.

    The sheet is what the office takes to a contractor conversation: one row per job, the quote, the
    cost, the difference and the share it ran over by.
    """
    from sliphaven.periods import month_bounds, parse_month

    today = context.clock.today()
    period = parse_month(month) if month else month_bounds(today.year, today.month)
    found = build_work_variance(context.connection, period)
    written = write_csv(
        Path(destination),
        ["completed", "work_order", "contractor", "summary", "quoted", "cost", "over"],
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
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "month": period.start.strftime("%Y-%m"),
            "variance_cents": found.variance.cents,
        },
        f"{written} quoted job(s), {found.variance} over, written to {destination}",
    )
