"""Repairs the marina paid for and never asked anybody to cover."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.unbilled_work import build_unbilled_work


@report.command("unbilled-work")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.pass_obj
def unbilled_work(context: AppContext, as_of: date | None) -> None:
    """Finished jobs whose cost never reached an invoice, oldest first.

    The money leaves the marina when the contractor is paid and comes back only when somebody bills
    the owner, so these jobs are the quietest loss in the book: no invoice, no reminder, no arrears
    list. The list carries what each is worth and how long it has been waiting.
    """
    found = build_unbilled_work(context.connection, as_of=as_of or context.clock.today())
    body = (
        table(
            ["work order", "completed", "where", "summary", "contractor", "cost"],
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
        if found.rows
        else "every finished job has been billed"
    )
    oldest = found.oldest
    footer = f"{found.count} job(s) unbilled, {found.total} at stake"
    if oldest is not None:
        footer += f"; oldest waiting since {oldest.completed_on.isoformat()}"
    context.emit(
        {
            "as_of": found.as_of.isoformat(),
            "count": found.count,
            "total_cents": found.total.cents,
            "by_contractor_cents": {
                name: amount.cents for name, amount in found.by_contractor().items()
            },
            "jobs": [
                {
                    "work_order": row.work_id,
                    "summary": row.summary,
                    "contractor": row.contractor,
                    "where": row.where,
                    "completed_on": row.completed_on.isoformat(),
                    "cost_cents": row.cost.cents,
                }
                for row in found.rows
            ],
        },
        body + f"\n{footer}",
    )
