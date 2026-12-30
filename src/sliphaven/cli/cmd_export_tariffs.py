"""The tariff record as a sheet the office can look back at."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext


@export.command("tariffs")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def tariffs_export(context: AppContext, destination: str) -> None:
    """Write every tariff in the order it took effect, with what moved from the one before it.

    The sheet is what the office opens when an owner asks why the season went up, so the price, the
    day and the change are all in the row.
    """
    from sliphaven.domain.reports.tariffs import build_tariff_history

    found = build_tariff_history(context.connection)
    written = write_csv(
        Path(destination),
        ["class", "season", "unit", "code", "from", "price", "change", "share"],
        [
            [
                row.berth_class.value,
                row.season.value,
                row.unit.value,
                row.code,
                row.effective_from.isoformat(),
                str(row.amount),
                str(row.change),
                str(row.share),
            ]
            for row in found.rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "rises": len(found.rises),
            "cuts": len(found.cuts),
        },
        f"{written} tariff(s) written to {destination}",
    )
