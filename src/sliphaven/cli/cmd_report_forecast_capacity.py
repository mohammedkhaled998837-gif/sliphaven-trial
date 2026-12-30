"""How full the yard is already booked to be."""

from __future__ import annotations

import click

from sliphaven.cli.kit import AppContext, DateParam, MoneyParam, listing, percent
from sliphaven.cli.report_group import report


@report.command("capacity-forecast")
@click.option("--from", "starting", default=None, type=DateParam(), help="First month to cover.")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months ahead to cover.",
)
@click.option(
    "--daily-rate",
    "daily_rate",
    default=None,
    type=MoneyParam(),
    help="What a free berth-day is worth. Defaults to the marina's monthly tariff over 30 days.",
)
@click.pass_obj
def capacity_forecast(
    context: AppContext, starting: object, months: int, daily_rate: object
) -> None:
    """Occupancy for the months ahead, from the agreements already on the books.

    The occupancy report looks back. This looks forward: how much of each month is already sold and
    what the rest is worth if it sells at the tariff.
    """
    from datetime import date
    from decimal import Decimal

    from sliphaven.cli.cmd_report_vacancy import default_rate
    from sliphaven.domain.reports.capacity_forecast import build_forecast
    from sliphaven.money import Money

    day = starting if isinstance(starting, date) else context.clock.today()
    first = date(day.year, day.month, 1)
    rate = daily_rate if isinstance(daily_rate, Money) else default_rate(context)
    found = build_forecast(
        context.connection, context.clock, starting=first, months=months, daily_rate=rate
    )
    body = listing(
        ["month", "booked berth-days", "capacity", "sold", "free berth-days", "worth"],
        [
            [
                row.month,
                str(row.booked_days),
                str(row.capacity_days),
                percent(
                    Decimal(row.booked_days) / Decimal(row.capacity_days)
                    if row.capacity_days
                    else Decimal(0)
                ),
                str(row.free_days),
                str(row.worth),
            ]
            for row in found.months
        ],
        "no month ahead has capacity",
        footer=(
            f"{len(found.months)} month(s), {found.booked_days} booked berth-days, "
            f"{found.free_days} free worth {found.worth}"
        ),
    )
    context.emit(
        {
            "months": [
                {
                    "month": row.month,
                    "booked_days": row.booked_days,
                    "capacity_days": row.capacity_days,
                    "free_days": row.free_days,
                    "worth_cents": row.worth.cents,
                }
                for row in found.months
            ],
            "booked_days": found.booked_days,
            "free_days": found.free_days,
            "worth_cents": found.worth.cents,
        },
        body,
    )
