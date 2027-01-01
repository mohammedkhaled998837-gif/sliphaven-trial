"""One berth's seasons."""

from __future__ import annotations

import click

from sliphaven.cli.kit import AppContext, listing, percent
from sliphaven.cli.report_group import report
from sliphaven.store.repositories import resolve


@report.command("berth-history")
@click.argument("berth_id")
@click.pass_obj
def berth_history(context: AppContext, berth_id: str) -> None:
    """Every contract that has sat on one berth, oldest first, with what it billed.

    `berth show` says what is on the berth now. This says who had it and what they paid, which is
    what a re-pricing argument is made of.
    """
    from sliphaven.domain.reports.berth_history import build_berth_history

    berth = resolve.berth(context.connection, context.clock, berth_id)
    found = build_berth_history(context.connection, context.clock, berth.id)
    body = listing(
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
                percent(row.collected_share),
            ]
            for row in found.seasons
        ],
        "that berth has never been let",
        footer=(
            f"berth {found.berth.code}: {len(found.seasons)} contract(s), "
            f"{len(found.owners)} owner(s), {found.billed} billed, {found.outstanding} owed"
        ),
    )
    context.emit(
        {
            "berth": found.berth.code,
            "berth_id": found.berth.id,
            "contracts": len(found.seasons),
            "owners": list(found.owners),
            "billed_cents": found.billed.cents,
            "outstanding_cents": found.outstanding.cents,
            "seasons": [
                {
                    "contract": row.contract_id,
                    "season": row.season.value,
                    "owner": row.owner_name,
                    "vessel": row.vessel_name,
                    "from": row.starts_on,
                    "to": row.ends_on,
                    "billed_cents": row.billed.cents,
                    "settled_cents": row.settled.cents,
                    "outstanding_cents": row.outstanding.cents,
                    "collected_share": str(row.collected_share),
                }
                for row in found.seasons
            ],
        },
        body,
    )
