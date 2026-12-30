"""The renewal chase list as a sheet the office can work through."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext


@export.command("renewals")
@click.option(
    "--days",
    default=120,
    show_default=True,
    type=click.IntRange(1, 730),
    help="How far ahead to look for contracts that end.",
)
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def renewals_export(context: AppContext, days: int, destination: str) -> None:
    """Write the contracts ending soon with what each is worth next season.

    The office works this list on paper and on the phone, so it carries the berth, the owner, the
    deposit still held, what the berth billed, what the renewal would bill and what would stop it.
    """
    from sliphaven.domain.reports.renewals import renewal_value

    found = renewal_value(context.connection, context.clock, today=context.clock.today(), days=days)
    written = write_csv(
        Path(destination),
        [
            "berth",
            "owner",
            "contract",
            "ends_on",
            "last_season",
            "next_season",
            "difference",
            "renewal_drafted",
            "blockers",
        ],
        [
            [
                row.berth_code,
                row.owner_name,
                row.contract_id,
                row.ends_on.isoformat(),
                str(row.billed_last_season),
                str(row.next_season),
                f"{row.difference.cents / 100:.2f}",
                "yes" if row.renewal_drafted else "no",
                "; ".join(row.blockers),
            ]
            for row in found.rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "days": days,
            "last_season_cents": found.last_season.cents,
            "next_season_cents": found.next_season.cents,
            "blocked_count": len(found.blocked),
        },
        f"{written} contract(s) ending in {days} days, written to {destination}",
    )
