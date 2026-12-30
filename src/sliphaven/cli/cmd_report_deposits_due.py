"""Deposits the marina has held longer than the season they were taken for."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, period_from_options, period_options, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.deposit_flow import (
    deposit_flow_by_owner,
    deposit_flow_series,
)
from sliphaven.domain.reports.deposits import deposits_kept_too_long
from sliphaven.money import Money


@report.command("deposits-due")
@click.option("--on", "on_day", default=None, type=DateParam(), help="Answer for this day.")
@click.option("--grace-days", default=30, show_default=True, type=click.IntRange(0, 365))
@click.pass_obj
def deposits_due(context: AppContext, on_day: date | None, grace_days: int) -> None:
    """Deposits still held after the berth was given up.

    A deposit is the owner's money. Holding it past the season it was taken for is how
    an office ends up owing somebody money it has already spent, so this names the ones
    that have been held past the grace period rather than leaving it to memory.
    """
    on = on_day or context.clock.today()
    rows = deposits_kept_too_long(context.connection, on=on, grace_days=grace_days)
    body = (
        table(
            ["owner", "berth", "held", "ended", "days since"],
            [
                [
                    row.owner_name,
                    row.berth_code,
                    str(row.held),
                    row.ended_on.isoformat() if row.ended_on else "not ended",
                    str(row.days_held_past_the_end(on)),
                ]
                for row in rows
            ],
        )
        if rows
        else f"no deposit has been held past {grace_days} days after the berth was given up"
    )
    context.emit(
        {
            "on": on.isoformat(),
            "grace_days": grace_days,
            "deposits": [
                {
                    "contract_id": row.contract_id,
                    "owner": row.owner_name,
                    "berth": row.berth_code,
                    "held_cents": row.held.cents,
                    "ended_on": row.ended_on.isoformat() if row.ended_on else None,
                    "days_since": row.days_held_past_the_end(on),
                }
                for row in rows
            ],
            "total_held_cents": Money.sum(row.held for row in rows).cents,
        },
        body + f"\n{len(rows)} deposit(s), {Money.sum(row.held for row in rows)} still held",
    )


@report.command("deposit-owners")
@period_options
@click.pass_obj
def deposit_owners(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """Whose deposits moved in a window, and where each holding ended up.

    The office answers "whose deposit is this" at the counter, and the answer has to come from
    the movements rather than from the contract total, which says what was agreed rather than
    what happened.
    """
    period = period_from_options(month, start, end)
    rows = deposit_flow_by_owner(context.connection, period)
    kinds = ("received", "refunded", "forfeited", "restored")
    body = (
        table(
            ["owner", *kinds, "net"],
            [
                [
                    row.owner_name,
                    *(str(row.by_kind.get(kind, Money.zero())) for kind in kinds),
                    str(row.net),
                ]
                for row in rows
            ],
        )
        if rows
        else "no deposit moved in that window"
    )
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "owners": [
                {
                    "owner": row.owner_name,
                    "by_kind_cents": {kind: amount.cents for kind, amount in row.by_kind.items()},
                    "net_cents": row.net.cents,
                }
                for row in rows
            ],
        },
        body,
    )


@report.command("deposit-trend")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the series covers, ending with this one.",
)
@click.pass_obj
def deposit_trend(context: AppContext, months: int) -> None:
    """What deposits moved each month, and what the marina held at each month end.

    The closing column is money the marina has to give back, so a season that grows it faster than
    it collects is a season that ends with a bill nobody budgeted for.
    """
    from sliphaven.periods import month_bounds

    today = context.clock.today()
    series = deposit_flow_series(
        context.connection, months=months, ending=month_bounds(today.year, today.month)
    )
    body = table(
        ["month", "received", "refunded", "kept", "restored", "held at end"],
        [
            [
                label,
                str(found.by_kind["received"]),
                str(found.by_kind["refunded"]),
                str(found.by_kind["forfeited"]),
                str(found.by_kind["restored"]),
                str(found.closing),
            ]
            for label, found in series
        ],
    )
    context.emit(
        {
            "months": [
                {
                    "month": label,
                    "by_kind_cents": {kind: amount.cents for kind, amount in found.by_kind.items()},
                    "closing_cents": found.closing.cents,
                    "reconciles": found.reconciles(),
                }
                for label, found in series
            ]
        },
        body,
    )
