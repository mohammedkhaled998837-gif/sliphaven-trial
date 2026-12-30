"""What a metre of berth earns, as the sheet a pricing meeting works from."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext, period_from_options, period_options


@export.command("berth-mix")
@period_options
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def berth_mix_export(
    context: AppContext,
    month: str | None,
    start: date | None,
    end: date | None,
    destination: str,
) -> None:
    """Write each berth class's revenue beside the water it occupies.

    A pricing meeting argues about a class, not a berth, so the sheet carries the class, its metres,
    its invoices, its revenue and what a metre earned.
    """
    from sliphaven.domain.reports.berth_mix import build_berth_mix

    period = period_from_options(month, start, end)
    found = build_berth_mix(context.connection, period)
    written = write_csv(
        Path(destination),
        ["class", "berths", "metres", "invoices", "billed", "per_metre"],
        [
            [
                row.berth_class.value,
                str(row.berths),
                str(row.metres),
                str(row.invoices),
                str(row.billed),
                str(row.per_metre),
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
            "per_metre_cents": found.per_metre.cents,
        },
        f"{written} class(es) written to {destination}",
    )
