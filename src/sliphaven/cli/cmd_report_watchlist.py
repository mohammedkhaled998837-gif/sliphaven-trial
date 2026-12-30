"""The accounts to look at before the season is renewed."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.watchlist import build_watchlist


@report.command("watchlist")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.pass_obj
def watchlist(context: AppContext, as_of: date | None) -> None:
    """Every owner with money outstanding, oldest debt first, and whether they are answering.

    Arrears say how much is owed and nothing else. This puts the age of the oldest unpaid invoice
    beside it, and says whether a payment plan is in place or a bill is being disputed, because an
    owner three months behind and silent is a different decision from one with a plan and a dispute.
    """
    today = as_of or context.clock.today()
    found = build_watchlist(context.connection, on=today)
    body = (
        table(
            ["owner", "owed", "oldest", "band", "open", "plan", "disputes"],
            [
                [
                    row.owner_name,
                    str(row.owed),
                    f"{row.oldest_days}d",
                    row.age_band,
                    str(row.open_invoices),
                    "yes" if row.on_plan else "",
                    str(row.disputing),
                ]
                for row in found.rows
            ],
        )
        if found.rows
        else "nobody owes the marina anything"
    )
    if found.rows:
        body += f"\n{found.count} account(s), {found.owed} owed, {len(found.silent)} silent"
    context.emit(
        {
            "on": today.isoformat(),
            "count": found.count,
            "owed_cents": found.owed.cents,
            "silent": len(found.silent),
            "by_band": found.by_band(),
            "accounts": [
                {
                    "owner": row.owner_id,
                    "owner_name": row.owner_name,
                    "owed_cents": row.owed.cents,
                    "oldest_days": row.oldest_days,
                    "band": row.age_band,
                    "open_invoices": row.open_invoices,
                    "on_plan": row.on_plan,
                    "disputing": row.disputing,
                    "silent": row.silent,
                }
                for row in found.rows
            ],
        },
        body,
    )
