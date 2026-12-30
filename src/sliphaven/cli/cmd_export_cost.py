"""What each berth earned against what it cost, as the sheet a winter of work is planned from."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, period_from_options, period_options


@export.command("cost-per-berth")
@period_options
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def cost_export(
    context: AppContext,
    month: str | None,
    start: date | None,
    end: date | None,
    destination: str,
) -> None:
    """Write each berth's revenue beside the repair money spent on it.

    The list is worked in the winter, so a berth whose work cost more than it billed is a row the
    office argues about rather than a memory.
    """
    from sliphaven.domain.reports.cost_per_berth import build_cost_report

    period = period_from_options(month, start, end)
    found = build_cost_report(context.connection, period)
    written = write_csv(
        Path(destination),
        ["dock", "berth", "billed", "jobs", "cost", "net", "cost_share"],
        [
            [
                row.dock_code,
                row.berth_code,
                str(row.billed),
                str(row.jobs),
                str(row.cost),
                str(row.net),
                str(row.cost_share),
            ]
            for row in found.rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "period": str(period),
            "billed_cents": found.billed.cents,
            "cost_cents": found.cost.cents,
            "losing_count": len(found.losing),
        },
        f"{written} berth(s) written to {destination}",
    )
