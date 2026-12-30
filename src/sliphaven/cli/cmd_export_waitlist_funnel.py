"""What became of the waiting list, as the sheet the office reviews it from."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, period_from_options, period_options


@export.command("waitlist-funnel")
@period_options
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def waitlist_funnel_export(
    context: AppContext,
    month: str | None,
    start: date | None,
    end: date | None,
    destination: str,
) -> None:
    """Write what the waiting list did in the period, and what it looks like now."""
    from sliphaven.domain.reports.waitlist_funnel import build_funnel_report

    period = period_from_options(month, start, end)
    found = build_funnel_report(context.connection, context.clock, period)
    rows = [
        ["offered", found.offered_in_period],
        ["placed", found.placed_in_period],
        ["withdrawn", found.withdrawn_in_period],
        ["still waiting", found.funnel.waiting],
        *[[f"waiting for {name}", count] for name, count in found.by_class],
    ]
    written = write_csv(
        Path(destination),
        ["measure", "count"],
        [[str(measure), str(count)] for measure, count in rows],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "waiting": found.funnel.waiting,
            "conversion": str(found.funnel.conversion),
        },
        f"{written} measure(s) written to {destination}",
    )
