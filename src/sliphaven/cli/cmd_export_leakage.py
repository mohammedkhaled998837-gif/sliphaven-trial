"""What the month gave away, as a sheet the season review reads beside the revenue."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext
from sliphaven.domain.reports.leakage import KINDS, build_leakage, months_with_leakage
from sliphaven.periods import month_bounds, parse_month


@export.command("leakage")
@click.option("--month", default=None, help="Month to export, as YYYY-MM. Defaults to this one.")
@click.option("--months", default=12, show_default=True, type=click.IntRange(1, 24))
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def leakage_export(context: AppContext, month: str | None, months: int, destination: str) -> None:
    """Write what the marina gave away, month by month, with the total against what it billed.

    The season review reads this beside the revenue: a marina giving away a tenth of its billing
    needs the figure in front of it, month by month, rather than four separate reports.
    """
    today = context.clock.today()
    period = parse_month(month) if month else month_bounds(today.year, today.month)
    history = months_with_leakage(context.connection, since=period.start, until=period.end)
    found = build_leakage(context.connection, period=period)
    rows = [[name, str(amount)] for name, amount in history]
    rows.extend(
        [
            ["the month's billing", str(found.billed)],
            ["the month's giveaways", str(found.total)],
            ["the month's share", f"{found.share:.3f}"],
            ["the biggest kind", found.worst or ""],
        ]
    )
    path = Path(destination)
    write_csv(path, ["month", "amount"], rows)
    context.emit(
        {
            "path": str(path),
            "months": len(history),
            "total_cents": found.total.cents,
            "billed_cents": found.billed.cents,
            "share": str(found.share),
            "kinds": list(KINDS),
        },
        f"{len(history)} month(s) written to {path}; {found.total} given away, {found.share:.1%}",
    )
