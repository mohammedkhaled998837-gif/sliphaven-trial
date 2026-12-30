"""What the marina made on the work it passed on."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, period_from_options, period_options, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.work_margin import build_work_margin


@report.command("work-margin")
@period_options
@click.pass_obj
def work_margin(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """Jobs billed in a period, what they cost and what the marina made on them.

    The margin is the only place the marina's own labour is visible: a season of jobs billed at cost
    says the yard is run as a favour, and a wide margin says owners are paying for the convenience.
    """
    period = period_from_options(month, start, end)
    found = build_work_margin(context.connection, period)
    body = (
        table(
            ["billed", "work order", "contractor", "summary", "cost", "charged", "margin"],
            [
                [
                    row.billed_on.isoformat(),
                    row.work_id,
                    row.contractor,
                    row.summary,
                    str(row.cost),
                    str(row.charged),
                    str(row.margin),
                ]
                for row in found.rows
            ],
        )
        if found.rows
        else "no job was billed in that window"
    )
    footer = (
        f"{found.count} job(s) billed: {found.charged} charged, {found.cost} cost,"
        f" {found.margin} kept"
    )
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "count": found.count,
            "charged_cents": found.charged.cents,
            "cost_cents": found.cost.cents,
            "margin_cents": found.margin.cents,
            "by_contractor": {
                name: {"cost_cents": cost.cents, "charged_cents": charged.cents}
                for name, (cost, charged) in found.by_contractor().items()
            },
            "jobs": [
                {
                    "work_order": row.work_id,
                    "summary": row.summary,
                    "contractor": row.contractor,
                    "billed_on": row.billed_on.isoformat(),
                    "cost_cents": row.cost.cents,
                    "charged_cents": row.charged.cents,
                    "margin_cents": row.margin.cents,
                }
                for row in found.rows
            ],
        },
        body + f"\n{footer}",
    )
