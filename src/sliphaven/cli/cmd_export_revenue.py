"""Revenue month by month, as the accountant's spreadsheet."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext
from sliphaven.domain.reports.revenue import revenue_series
from sliphaven.money import Money
from sliphaven.periods import DateRange, month_bounds, parse_month


@export.command("revenue")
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
def revenue_export(context: AppContext, month: str | None, months: int, destination: str) -> None:
    """Revenue month by month and kind by kind, for the accountant's spreadsheet."""

    today = context.clock.today()
    ending = parse_month(month) if month else month_bounds(today.year, today.month)
    start_month = ending.start.year * 12 + ending.start.month - months
    first_year, first_month = divmod(start_month, 12)
    period = DateRange(date(first_year, first_month + 1, 1), ending.end)
    found = revenue_series(context.connection, period)
    kinds = found.kinds
    rows = [
        [
            name,
            *(str(found.by_kind[kind].get(name, Money.zero())) for kind in kinds),
            str(found.month_total(name)),
        ]
        for name in found.months
    ]
    written = write_csv(
        Path(destination),
        ["month", *(kind.value for kind in kinds), "total"],
        rows,
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "total_cents": found.total.cents,
        },
        f"{written} month(s), {found.total} recognised, written to {destination}",
    )
