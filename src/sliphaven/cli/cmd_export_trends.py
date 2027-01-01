"""The marina's money month by month, as the sheet an owner reads at a year end."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext
from sliphaven.domain.reports.desk_day import build_desk_day
from sliphaven.domain.reports.trends import monthly_summary
from sliphaven.money import Money
from sliphaven.periods import month_bounds, parse_month


@export.command("trends")
@click.option("--month", default=None, help="Last month of the window, as YYYY-MM.")
@click.option(
    "--months",
    default=12,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the window covers, ending with that month.",
)
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def trends_export(context: AppContext, month: str | None, months: int, destination: str) -> None:
    """Write the month-by-month summary: billed, collected, owed, cash, deposits, revenue."""
    today = context.clock.today()
    ending = parse_month(month) if month else month_bounds(today.year, today.month)
    rows = monthly_summary(context.connection, context.clock, months=months, ending=ending)
    written = write_csv(
        Path(destination),
        [
            "month",
            "billed",
            "collected",
            "still_owed",
            "cash",
            "receivable",
            "deposits_held",
            "revenue",
        ],
        [
            [
                row.month,
                str(row.billed),
                str(row.collected),
                str(row.still_owed),
                str(row.cash),
                str(row.receivable),
                str(row.deposits_held),
                str(row.revenue),
            ]
            for row in rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "from": rows[0].month if rows else None,
            "to": rows[-1].month if rows else None,
            "revenue_cents": Money.sum(row.revenue for row in rows).cents,
        },
        f"{written} month(s) written to {destination}",
    )


@export.command("desk-day")
@click.option("--on", "day", default=None, type=click.DateTime(), help="Defaults to today.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def desk_day_export(context: AppContext, day: object | None, destination: str) -> None:
    """One day at the desk as a file, for the book the office keeps beside the till."""
    from datetime import date as _date

    on = day.date() if isinstance(day, __import__("datetime").datetime) else context.clock.today()
    found = build_desk_day(context.connection, context.clock, day=on)
    written = write_csv(
        Path(destination),
        ["where", "amount"],
        [
            *[[method, str(amount)] for method, amount in sorted(found.taken.items())],
            ["taken in total", str(found.total_taken)],
            ["billed", str(found.billed)],
            ["voided", str(found.voided)],
            ["credited", str(found.credited)],
            ["payments reversed", str(found.reversed_payments)],
            ["deposits moved", str(found.deposits_moved)],
            ["refunded", str(found.given_back)],
            ["written off", str(found.given_up)],
            ["held for owners", str(found.deposits_still_held)],
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "day": on.isoformat(),
            "taken_cents": found.total_taken.cents,
            "quiet": found.quiet,
        },
        f"{written} line(s) for {_date.fromisoformat(on.isoformat())}, written to {destination}",
    )
