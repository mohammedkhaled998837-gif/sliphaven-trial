"""The owners who left, as the sheet the office works through before a season."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, period_from_options, period_options


@export.command("churn")
@period_options
@click.option(
    "--grace-days",
    default=0,
    show_default=True,
    type=click.IntRange(0, 365),
    help="Days a renewal has to be drafted before the boat counts as gone.",
)
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def churn_export(
    context: AppContext,
    month: str | None,
    start: date | None,
    end: date | None,
    grace_days: int,
    destination: str,
) -> None:
    """Write the contracts that ended without a renewal, with what the berth billed.

    The office works this list in the off season: a boat that left is worth one phone call before
    the tariff for the next season goes out.
    """
    from sliphaven.domain.reports.churn import build_churn_report

    period = period_from_options(month, start, end)
    found = build_churn_report(context.connection, period, grace_days=grace_days)
    written = write_csv(
        Path(destination),
        ["owner", "berth", "ended_on", "billed"],
        [
            [row.owner_name, row.berth_code, row.ended_on.isoformat(), str(row.billed)]
            for row in found.rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "period": str(period),
            "ended": found.ended,
            "churn": str(found.rate),
            "left_cents": found.left.cents,
        },
        f"{written} owner(s) written to {destination}",
    )
