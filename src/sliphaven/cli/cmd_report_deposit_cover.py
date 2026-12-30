"""Owners who are behind while the marina holds their deposit."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.deposit_cover import build_deposit_cover


@report.command("deposit-cover")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.option(
    "--covered-only", is_flag=True, help="Only the accounts the deposit would settle in full."
)
@click.pass_obj
def deposit_cover(context: AppContext, as_of: date | None, covered_only: bool) -> None:
    """Contracts that owe money while a deposit is held against them, largest debt first.

    The deposit is the owner's money in the marina's account, and a contract behind on the rent is
    the case it was taken for. The report says who owes, how much is held, and what would still be
    owed after `contract deposit apply`, so the office does not send cash back and chase the balance
    in the same week.
    """
    today = as_of or context.clock.today()
    found = build_deposit_cover(context.connection, on=today, only_covered=covered_only)
    body = (
        table(
            ["owner", "berth", "held", "owed", "covers", "shortfall"],
            [
                [
                    row.owner_name,
                    row.berth_code,
                    str(row.held),
                    str(row.owed),
                    str(row.covers),
                    str(row.shortfall),
                ]
                for row in found.rows
            ],
        )
        if found.rows
        else "nobody is behind while a deposit is held"
    )
    if found.rows:
        body += (
            f"\n{found.count} account(s): {found.covered} of the {found.owed} owed is covered, "
            f"{found.shortfall} would still be outstanding"
        )
    context.emit(
        {
            "on": today.isoformat(),
            "count": found.count,
            "owed_cents": found.owed.cents,
            "covered_cents": found.covered.cents,
            "shortfall_cents": found.shortfall.cents,
            "settled_in_full": len(found.settled_in_full),
            "accounts": [
                {
                    "contract": row.contract_id,
                    "owner": row.owner_id,
                    "owner_name": row.owner_name,
                    "berth": row.berth_code,
                    "held_cents": row.held.cents,
                    "owed_cents": row.owed.cents,
                    "covers_cents": row.covers.cents,
                    "shortfall_cents": row.shortfall.cents,
                    "cover_share": str(row.cover_share),
                }
                for row in found.rows
            ],
        },
        body,
    )
