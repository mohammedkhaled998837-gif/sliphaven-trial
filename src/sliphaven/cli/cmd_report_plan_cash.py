"""What the plans on the book put in the bank in the months ahead."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.plan_cash import build_plan_cash


@report.command("plan-cash")
@click.option("--on", "on_day", default=None, type=DateParam(), help="Count from this day.")
@click.option("--months", default=6, show_default=True, type=click.IntRange(1, 36))
@click.pass_obj
def plan_cash(context: AppContext, on_day: date | None, months: int) -> None:
    """The instalments the plans promise, month by month.

    The office agrees a schedule because it needs to know what is coming: this is that
    answer, with each month's instalments and what they add up to. A plan that was called
    off contributes nothing, because a promise nobody is keeping is not a forecast.
    """
    on = on_day or context.clock.today()
    found = build_plan_cash(context.connection, context.clock, on=on, months=months)
    rows = [[row.month, str(row.instalments), str(row.due)] for row in found.rows]
    body = (
        table(["month", "instalments", "due"], rows)
        if rows
        else "no plan has an instalment falling due in that window"
    )
    context.emit(
        {
            "on": on.isoformat(),
            "months": months,
            "rows": [
                {"month": row.month, "instalments": row.instalments, "due_cents": row.due.cents}
                for row in found.rows
            ],
            "total_cents": found.total.cents,
            "instalments": found.count,
        },
        body + f"\n{found.count} instalment(s) promised from {on}: {found.total} in total",
    )
