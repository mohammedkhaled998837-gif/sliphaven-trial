"""What the season earned, month by month and kind by kind."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, period_from_options, period_options, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.revenue import revenue_by_dock, revenue_series
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds, parse_month


@report.command("revenue")
@click.option("--month", default=None, help="Last month of the window, as YYYY-MM.")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the window covers, ending with that month.",
)
@click.pass_obj
def revenue_series_report(context: AppContext, month: str | None, months: int) -> None:
    """What the season earned, month by month and kind by kind.

    The single-month report answers what one month earned. This answers which part of the
    tariff earned it over a season, so power income falling while berthing holds shows up as
    two columns rather than two reports.
    """

    today = context.clock.today()
    ending = parse_month(month) if month else month_bounds(today.year, today.month)
    start_month = ending.start.year * 12 + ending.start.month - months
    first_year, first_month = divmod(start_month, 12)
    period = DateRange(date(first_year, first_month + 1, 1), ending.end)
    found = revenue_series(context.connection, period)
    kinds = found.kinds
    body = (
        table(
            ["month", *(kind.value for kind in kinds), "total"],
            [
                [
                    name,
                    *(str(found.by_kind[kind].get(name, Money.zero())) for kind in kinds),
                    str(found.month_total(name)),
                ]
                for name in found.months
            ],
        )
        if found.months
        else "nothing was billed in that window"
    )
    footer = (
        f"{period.start.strftime('%Y-%m')} to {period.end.strftime('%Y-%m')}: "
        f"{found.total} recognised over {len(found.months)} month(s)"
    )
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "kinds": [kind.value for kind in kinds],
            "months": [
                {
                    "month": name,
                    "by_kind_cents": {
                        kind.value: found.by_kind[kind].get(name, Money.zero()).cents
                        for kind in kinds
                    },
                    "total_cents": found.month_total(name).cents,
                }
                for name in found.months
            ],
            "total_cents": found.total.cents,
        },
        body + "\n" + footer,
    )


@report.command("revenue-docks")
@period_options
@click.pass_obj
def revenue_docks(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """What each dock's berths earned in a window, kind by kind.

    A pontoon that earns the least and costs the most is a decision about the tariff, not about
    an owner, so the revenue is read the way the marina prices and repairs.
    """
    period = period_from_options(month, start, end)
    rows = revenue_by_dock(context.connection, period)
    kinds = sorted({kind for row in rows for kind in row.by_kind}, key=lambda k: k.value)
    body = (
        table(
            ["dock", *(kind.value for kind in kinds), "total"],
            [
                [
                    row.dock_name,
                    *(str(row.by_kind.get(kind, Money.zero())) for kind in kinds),
                    str(row.total),
                ]
                for row in rows
            ],
        )
        if rows
        else "nothing was billed in that window"
    )
    total = Money.sum(row.total for row in rows)
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "kinds": [kind.value for kind in kinds],
            "docks": [
                {
                    "dock": row.dock_name,
                    "by_kind_cents": {
                        kind.value: amount.cents for kind, amount in row.by_kind.items()
                    },
                    "total_cents": row.total.cents,
                }
                for row in rows
            ],
            "total_cents": total.cents,
        },
        body + f"\n{total} recognised across {len(rows)} dock(s)",
    )
