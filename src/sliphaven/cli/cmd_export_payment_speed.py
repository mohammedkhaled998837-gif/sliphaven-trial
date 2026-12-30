"""How fast each month's invoices were paid, as the sheet the office chases from."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext


@export.command("payment-speed")
@click.option("--month", default=None, help="Last month of the window, as YYYY-MM.")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the window covers, ending with that month.",
)
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def payment_speed_export(
    context: AppContext, month: str | None, months: int, destination: str
) -> None:
    """Write how many days each month's invoices took to settle, and what is still unpaid.

    The office chases from this sheet, so a month whose average has climbed is the row it starts
    with, and the money still out is in the same row.
    """
    from sliphaven.domain.reports.payment_speed import build_speed_report
    from sliphaven.periods import month_bounds, parse_month

    today = context.clock.today()
    ending = parse_month(month) if month else month_bounds(today.year, today.month)
    found = build_speed_report(context.connection, months=months, ending=ending)
    written = write_csv(
        Path(destination),
        ["month", "invoices", "settled", "average_days", "unpaid"],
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
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "average_days": str(found.average_days),
            "unpaid_cents": found.unpaid.cents,
        },
        f"{written} month(s) written to {destination}",
    )
