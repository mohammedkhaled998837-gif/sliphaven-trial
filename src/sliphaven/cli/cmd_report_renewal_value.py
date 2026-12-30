"""What the season's renewals are worth at the tariff in force."""

from __future__ import annotations

import click

from sliphaven.cli.kit import AppContext, listing
from sliphaven.cli.report_group import report


@report.command("renewal-value")
@click.option(
    "--days",
    default=120,
    show_default=True,
    type=click.IntRange(1, 730),
    help="How far ahead to look for contracts that end.",
)
@click.pass_obj
def renewal_value(context: AppContext, days: int) -> None:
    """What the contracts ending soon are worth next season, against what they billed.

    `report renewals` says who to chase. This says what chasing them is worth, and whether the
    tariff in force lifts the season or quietly drops it.
    """
    from sliphaven.domain.reports.renewals import renewal_value as build

    found = build(context.connection, context.clock, today=context.clock.today(), days=days)
    body = listing(
        ["berth", "owner", "ends", "last season", "next season", "difference"],
        [
            [
                row.berth_code,
                row.owner_name,
                row.ends_on.isoformat(),
                str(row.billed_last_season),
                str(row.next_season),
                f"{row.difference.cents:+d}",
            ]
            for row in found.rows
        ],
        "no contract ends in that window",
        footer=(
            f"{len(found.rows)} contract(s), {found.last_season} last season, "
            f"{found.next_season} next season, {found.difference.cents:+d} cents, "
            f"{len(found.blocked)} blocked"
        ),
    )
    context.emit(
        {
            "days": days,
            "last_season_cents": found.last_season.cents,
            "next_season_cents": found.next_season.cents,
            "difference_cents": found.difference.cents,
            "blocked_count": len(found.blocked),
            "contracts": [
                {
                    "contract": row.contract_id,
                    "berth": row.berth_code,
                    "owner": row.owner_name,
                    "ends_on": row.ends_on.isoformat(),
                    "last_season_cents": row.billed_last_season.cents,
                    "next_season_cents": row.next_season.cents,
                    "difference_cents": row.difference.cents,
                    "renewal_drafted": row.renewal_drafted,
                    "blockers": list(row.blockers),
                }
                for row in found.rows
            ],
        },
        body,
    )
