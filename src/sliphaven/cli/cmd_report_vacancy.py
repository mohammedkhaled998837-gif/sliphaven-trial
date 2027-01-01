"""Berths that are about to come free."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, MoneyParam, listing
from sliphaven.cli.report_group import report
from sliphaven.money import Money


@report.command("vacancy")
@click.option("--on", default=None, type=DateParam(), help="The day to read it on.")
@click.option(
    "--days",
    default=30,
    show_default=True,
    type=click.IntRange(1, 365),
    help="How far ahead to look for berths coming free.",
)
@click.option(
    "--daily-rate",
    "daily_rate",
    default=None,
    type=MoneyParam(),
    help="What a free berth-day is worth. Defaults to the marina's monthly tariff over 30 days.",
)
@click.pass_obj
def vacancy(context: AppContext, on: date | None, days: int, daily_rate: object) -> None:
    """Which berths are free now, which come free soon, and what filling them is worth.

    A berth that frees in a fortnight is a phone call this week. The renewals list looks at
    contracts; this looks at the berth.
    """
    from sliphaven.domain.reports.vacancy import build_vacancy_report
    from sliphaven.money import Money

    day = on if on is not None else context.clock.today()
    rate = daily_rate if isinstance(daily_rate, Money) else default_rate(context, day)
    found = build_vacancy_report(
        context.connection, context.clock, on=day, days=days, daily_rate=rate
    )
    body = listing(
        ["dock", "berth", "free on", "held by", "days free", "worth"],
        [
            [
                row.dock_code,
                row.berth_code,
                row.free_on.isoformat() if row.free_on is not None else "now",
                row.held_by or "-",
                str(row.free_days),
                str(row.worth),
            ]
            for row in found.rows
        ],
        "every berth is taken past that window",
        footer=(
            f"{found.count} berth(s), {len(found.free_today)} free today, "
            f"{found.worth} at {rate} a day"
        ),
    )
    context.emit(
        {
            "on": day.isoformat(),
            "days": days,
            "count": found.count,
            "free_today": len(found.free_today),
            "worth_cents": found.worth.cents,
            "daily_rate_cents": rate.cents,
            "berths": [
                {
                    "berth": row.berth_code,
                    "dock": row.dock_code,
                    "free_on": row.free_on.isoformat() if row.free_on is not None else None,
                    "held_by": row.held_by,
                    "free_days": row.free_days,
                    "worth_cents": row.worth.cents,
                }
                for row in found.rows
            ],
        },
        body,
    )


def default_rate(context: AppContext, on: date | None = None) -> Money:
    """A berth-day at the marina's own monthly tariff, or nothing when none is in force."""
    from datetime import timedelta

    from sliphaven.domain.reports.gaps import daily_rate as rate_for
    from sliphaven.periods import DateRange

    today = on or context.clock.today()
    rate, _berth = rate_for(
        context.connection, context.clock, DateRange(today, today + timedelta(days=1))
    )
    return rate
