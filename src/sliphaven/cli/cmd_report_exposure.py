"""What the marina holds against what it is owed, owner by owner."""

from __future__ import annotations

import click

from sliphaven.cli.kit import AppContext, listing
from sliphaven.cli.report_group import report


@report.command("exposure")
@click.option(
    "--exposed-only", is_flag=True, help="Only the owners whose debt is bigger than their deposit."
)
@click.pass_obj
def exposure(context: AppContext, exposed_only: bool) -> None:
    """Deposits held against debts owed, so a deposit that only looks like cover is visible.

    A deposit is the owner's money and an unpaid invoice is the marina's, and they are usually
    reported apart. Read together they say who the marina would have to pay if the boat left today.
    """
    from sliphaven.domain.reports.exposure import build_exposure_report

    found = build_exposure_report(context.connection)
    rows = found.exposed if exposed_only else found.rows
    body = listing(
        ["owner", "held", "owed", "net"],
        [[row.owner_name, str(row.held), str(row.owed), str(row.net)] for row in rows],
        "no owner owes more than the marina holds for them"
        if exposed_only
        else "no owner is on the books",
        footer=(
            f"{len(rows)} owner(s), {found.held} held, {found.owed} owed, "
            f"{found.uncovered} uncovered"
        ),
    )
    context.emit(
        {
            "held_cents": found.held.cents,
            "owed_cents": found.owed.cents,
            "net_cents": found.net.cents,
            "exposed_count": len(found.exposed),
            "uncovered_cents": found.uncovered.cents,
            "owners": [
                {
                    "owner": row.owner_name,
                    "held_cents": row.held.cents,
                    "owed_cents": row.owed.cents,
                    "net_cents": row.net.cents,
                    "exposed": row.exposed,
                }
                for row in rows
            ],
        },
        body,
    )
