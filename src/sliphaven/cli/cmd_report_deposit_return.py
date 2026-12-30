"""Deposits still held on contracts that have ended."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.deposit_return import build_deposit_return


@report.command("deposit-return")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.pass_obj
def deposit_return(context: AppContext, as_of: date | None) -> None:
    """Contracts that have ended with a deposit still held, the longest held first.

    A deposit is the owner's money, and a contract that has ended is a deposit that should have gone
    back. Nobody notices one left behind: it sits in the liability and the marina carries somebody
    else's money for a season. The list is what the office rings through before the year closes.
    """
    today = as_of or context.clock.today()
    found = build_deposit_return(context.connection, on=today)
    body = (
        table(
            ["ended", "held for", "owner", "berth", "held", "days"],
            [
                [
                    row.ended_on.isoformat(),
                    row.status,
                    row.owner_name,
                    row.berth_code,
                    str(row.held),
                    str(row.days_held),
                ]
                for row in found.rows
            ],
        )
        if found.rows
        else "every deposit on a contract that has ended has gone back"
    )
    if found.rows:
        body += f"\n{found.count} deposit(s), {found.held} held"
    context.emit(
        {
            "on": today.isoformat(),
            "count": found.count,
            "held_cents": found.held.cents,
            "over_a_season": len(found.older_than(180)),
            "by_owner": found.by_owner(),
            "deposits": [
                {
                    "contract": row.contract_id,
                    "owner": row.owner_id,
                    "owner_name": row.owner_name,
                    "berth": row.berth_code,
                    "ended_on": row.ended_on.isoformat(),
                    "status": row.status,
                    "held_cents": row.held.cents,
                    "days_held": row.days_held,
                }
                for row in found.rows
            ],
        },
        body,
    )
