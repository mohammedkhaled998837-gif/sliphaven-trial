"""Water: what the readings recorded and what the invoices charged for it.

One command, in its own module for the same reason the power report has one: a
report that reads two sources and explains the gap between them deserves the space
to say so.
"""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, listing, period_from_options, period_options
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.water import build_water_report, water_series
from sliphaven.periods import month_bounds, parse_month


@report.command("water")
@period_options
@click.pass_obj
def water(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """Water: what the readings recorded and what was charged for it."""
    period = period_from_options(month, start, end)
    report_of_water = build_water_report(context.connection, period)
    rate = report_of_water.cents_per_cubic_metre
    body = listing(
        ["berth", "litres"],
        [[entry.berth_code, str(entry.litres)] for entry in report_of_water.by_berth],
        "no water meter was read in that period",
        footer=(
            f"read {report_of_water.metered_litres} litres, "
            f"billed {report_of_water.billed_litres} litres, revenue {report_of_water.revenue}"
            + (f" at {rate} cents a cubic metre" if rate is not None else "")
        ),
    )
    from sliphaven.domain.dials import vacant_usage

    vacant = vacant_usage(context.connection, "water", period.start, period.end)
    if vacant:
        body += f"\nUnoccupied usage {vacant / 1:g} litres, billed to nobody"
    context.emit(
        {
            "period": str(period),
            "vacant_litres": vacant,
            "metered_litres": report_of_water.metered_litres,
            "billed_litres": report_of_water.billed_litres,
            "included_litres": report_of_water.included_litres,
            "revenue_cents": report_of_water.revenue.cents,
            "cents_per_cubic_metre": rate,
            "by_berth": [
                {"berth": entry.berth_code, "litres": entry.litres}
                for entry in report_of_water.by_berth
            ],
        },
        body,
    )


@report.command("water-trend")
@click.option("--month", default=None, help="Last month of the window, as YYYY-MM.")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the series covers, ending with that month.",
)
@click.pass_obj
def water_trend(context: AppContext, month: str | None, months: int) -> None:
    """Water month by month: litres read, litres charged, and what was left unbilled."""
    today = context.clock.today()
    ending = parse_month(month) if month else month_bounds(today.year, today.month)
    series = water_series(context.connection, months=months, ending=ending)
    body = listing(
        ["month", "litres read", "litres charged", "unbilled litres", "revenue"],
        [
            [
                row.month,
                str(row.metered_litres),
                str(row.billed_litres),
                str(row.unbilled_litres),
                str(row.revenue),
            ]
            for row in series
        ],
        "no water meter was read in that window",
        footer=f"{len(series)} month(s), "
        f"{sum(row.revenue.cents for row in series) / 100:.2f} earned",
    )
    context.emit(
        {
            "months": [
                {
                    "month": row.month,
                    "metered_litres": row.metered_litres,
                    "billed_litres": row.billed_litres,
                    "unbilled_litres": row.unbilled_litres,
                    "revenue_cents": row.revenue.cents,
                }
                for row in series
            ]
        },
        body,
    )
