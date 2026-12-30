"""The deposits and the debts as the sheet the office chases from."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext


@export.command("exposure")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def exposure_export(context: AppContext, destination: str) -> None:
    """Write every owner's held deposits beside what they owe.

    The office works this list before it hands a deposit back, so the net and the uncovered part are
    in the same row as the owner.
    """
    from sliphaven.domain.reports.exposure import build_exposure_report

    found = build_exposure_report(context.connection)
    written = write_csv(
        Path(destination),
        ["owner", "held", "owed", "net", "exposed"],
        [
            [
                row.owner_name,
                str(row.held),
                str(row.owed),
                str(row.net),
                "yes" if row.exposed else "no",
            ]
            for row in found.rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "held_cents": found.held.cents,
            "owed_cents": found.owed.cents,
            "uncovered_cents": found.uncovered.cents,
        },
        f"{written} owner(s) written to {destination}",
    )
