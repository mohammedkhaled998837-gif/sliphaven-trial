"""The contracts ending this season, and what still has to be done on each."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.season_close import build_season_close


@report.command("season-close")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.option(
    "--days",
    default=120,
    show_default=True,
    type=click.IntRange(1, 200),
    help="How far ahead to look.",
)
@click.pass_obj
def season_close(context: AppContext, as_of: date | None, days: int) -> None:
    """Every contract ending inside the window, with the blockers named on each.

    Closing a contract is not a date passing: the balance has to be cleared, the deposit given
    back, and the boat insured for the days it is still on the berth. The office finds out which of
    those it forgot when the owner rings in October, so this is the checklist with the blockers.
    """
    today = as_of or context.clock.today()
    found = build_season_close(context.connection, on=today, window_days=days)
    body = (
        table(
            ["ends", "owner", "berth", "balance", "deposit", "blockers"],
            [
                [
                    row.ends_on.isoformat(),
                    row.owner_name,
                    row.berth_code,
                    str(row.balance),
                    str(row.deposit),
                    "ready" if row.ready else "; ".join(row.blockers),
                ]
                for row in found.rows
            ],
        )
        if found.rows
        else "no contract ends inside that window"
    )
    if found.rows:
        body += (
            f"\n{found.count} closing, {len(found.ready)} ready, {len(found.blocked)} blocked; "
            f"{found.owed} owed and {found.held} still held"
        )
    context.emit(
        {
            "on": today.isoformat(),
            "window_days": days,
            "count": found.count,
            "ready": len(found.ready),
            "blocked": len(found.blocked),
            "owed_cents": found.owed.cents,
            "held_cents": found.held.cents,
            "by_blocker": found.by_blocker(),
            "contracts": [
                {
                    "contract": row.contract_id,
                    "owner": row.owner_id,
                    "owner_name": row.owner_name,
                    "berth": row.berth_code,
                    "ends_on": row.ends_on.isoformat(),
                    "balance_cents": row.balance.cents,
                    "deposit_cents": row.deposit.cents,
                    "insured_until": row.insured_until.isoformat() if row.insured_until else None,
                    "blockers": list(row.blockers),
                    "ready": row.ready,
                }
                for row in found.rows
            ],
        },
        body,
    )
