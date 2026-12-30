"""How long owners take to pay."""

from __future__ import annotations

import click

from sliphaven.cli.kit import AppContext, table
from sliphaven.cli.report_group import report


@report.command("payment-speed")
@click.option("--month", default=None, help="Last month of the window, as YYYY-MM.")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the series covers, ending with that month.",
)
@click.pass_obj
def payment_speed(context: AppContext, month: str | None, months: int) -> None:
    """How many days owners took to settle the invoices issued in each month.

    Collection says how much came in. This says how fast, so a marina being paid the same amount
    later and later can see it before the arrears figure moves.
    """
    from sliphaven.domain.reports.payment_speed import build_speed_report
    from sliphaven.periods import month_bounds, parse_month

    today = context.clock.today()
    ending = parse_month(month) if month else month_bounds(today.year, today.month)
    found = build_speed_report(context.connection, months=months, ending=ending)
    body = table(
        ["month", "invoices", "settled", "average days", "still unpaid"],
        [
            [
                row.month,
                str(row.invoices),
                str(row.settled),
                str(row.average_days),
                str(row.unpaid),
            ]
            for row in found.months
        ],
    )
    context.emit(
        {
            "average_days": str(found.average_days),
            "unpaid_cents": found.unpaid.cents,
            "months": [
                {
                    "month": row.month,
                    "invoices": row.invoices,
                    "settled": row.settled,
                    "average_days": str(row.average_days),
                    "unpaid_cents": row.unpaid.cents,
                }
                for row in found.months
            ],
        },
        body,
    )
