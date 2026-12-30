"""How much of each month came from seasonal boats and how much from passing ones."""

from __future__ import annotations

import click

from sliphaven.cli.kit import AppContext, listing, percent
from sliphaven.cli.report_group import report


@report.command("moorage-mix")
@click.option("--month", default=None, help="Last month of the window, as YYYY-MM.")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the window covers, ending with that month.",
)
@click.pass_obj
def moorage_mix(context: AppContext, month: str | None, months: int) -> None:
    """Seasonal money against transient money, month by month.

    A marina that lives on transients fills in the summer; one that lives on contracts does the
    opposite. The mix says which one this is, which a tariff and a marketing budget both turn on.
    """
    from sliphaven.domain.reports.moorage_mix import build_mix_report
    from sliphaven.periods import month_bounds, parse_month

    today = context.clock.today()
    ending = parse_month(month) if month else month_bounds(today.year, today.month)
    found = build_mix_report(context.connection, months=months, ending=ending)
    body = listing(
        ["month", "seasonal", "transient", "total", "transient share"],
        [
            [
                row.month,
                str(row.seasonal),
                str(row.transient),
                str(row.total),
                percent(row.transient_share),
            ]
            for row in found.months
        ],
        "no invoice was issued in that window",
        footer=(
            f"{len(found.months)} month(s), {found.seasonal} seasonal, "
            f"{found.transient} transient ({percent(found.transient_share)})"
        ),
    )
    context.emit(
        {
            "seasonal_cents": found.seasonal.cents,
            "transient_cents": found.transient.cents,
            "transient_share": str(found.transient_share),
            "months": [
                {
                    "month": row.month,
                    "seasonal_cents": row.seasonal.cents,
                    "transient_cents": row.transient.cents,
                    "transient_share": str(row.transient_share),
                }
                for row in found.months
            ],
        },
        body,
    )
