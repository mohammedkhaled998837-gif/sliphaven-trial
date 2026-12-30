"""Owners who left when their contract ended."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, listing, percent, period_from_options, period_options
from sliphaven.cli.report_group import report


@report.command("churn")
@period_options
@click.option(
    "--grace-days",
    default=0,
    show_default=True,
    type=click.IntRange(0, 365),
    help="Days a renewal has to be drafted before the boat counts as gone.",
)
@click.pass_obj
def churn(
    context: AppContext,
    month: str | None,
    start: date | None,
    end: date | None,
    grace_days: int,
) -> None:
    """Contracts that ended and were not renewed, with what those berths billed.

    `report renewals` says who is about to leave. This says who already did, which is the number
    that explains a season that billed less than the one before it.
    """
    from sliphaven.domain.reports.churn import build_churn_report

    period = period_from_options(month, start, end)
    found = build_churn_report(context.connection, period, grace_days=grace_days)
    body = listing(
        ["owner", "berth", "ended", "billed"],
        [
            [row.owner_name, row.berth_code, row.ended_on.isoformat(), str(row.billed)]
            for row in found.rows
        ],
        "every contract that ended in that window was renewed",
        footer=(
            f"{len(found.rows)} of {found.ended} contract(s) left, "
            f"{percent(found.rate)} churn, {found.left} billed while they were here"
        ),
    )
    context.emit(
        {
            "period": str(period),
            "grace_days": grace_days,
            "ended": found.ended,
            "left_count": len(found.rows),
            "churn": str(found.rate),
            "left_cents": found.left.cents,
            "owners": [
                {
                    "contract": row.contract_id,
                    "owner": row.owner_name,
                    "berth": row.berth_code,
                    "ended_on": row.ended_on.isoformat(),
                    "billed_cents": row.billed.cents,
                }
                for row in found.rows
            ],
        },
        body,
    )
