"""One berth's seasons as a sheet."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext
from sliphaven.store.repositories import resolve


@export.command("berth-history")
@click.argument("berth_id")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def berth_history_export(context: AppContext, berth_id: str, destination: str) -> None:
    """Write every contract that has sat on one berth, with its money.

    The sheet is what the office opens when a berth is argued about: who had it, what they were
    charged, what came in and what is still owed.
    """
    from sliphaven.domain.reports.berth_history import build_berth_history

    berth = resolve.berth(context.connection, context.clock, berth_id)
    found = build_berth_history(context.connection, context.clock, berth.id)
    written = write_csv(
        Path(destination),
        ["season", "owner", "vessel", "from", "to", "billed", "settled", "owed", "collected"],
        [
            [
                row.season.value,
                row.owner_name,
                row.vessel_name,
                row.starts_on,
                row.ends_on,
                str(row.billed),
                str(row.settled),
                str(row.outstanding),
                str(row.collected_share),
            ]
            for row in found.seasons
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "berth": found.berth.code,
            "billed_cents": found.billed.cents,
            "outstanding_cents": found.outstanding.cents,
        },
        f"{written} season(s) of berth {found.berth.code} written to {destination}",
    )
