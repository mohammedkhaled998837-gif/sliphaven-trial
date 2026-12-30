"""Invoices an owner has queried, and how the office answered."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, period_from_options, period_options, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.disputes import (
    build_dispute_report,
    dispute_series,
    disputes_by_owner,
)


@report.command("dispute-trend")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the series covers, ending with this one.",
)
@click.pass_obj
def dispute_trend(context: AppContext, months: int) -> None:
    """Queries raised and answered per month, and the money waiting at each month end."""
    from sliphaven.periods import month_bounds

    today = context.clock.today()
    series = dispute_series(
        context.connection, months=months, ending=month_bounds(today.year, today.month)
    )
    body = table(
        ["month", "raised", "answered", "waiting"],
        [
            [label, str(raised), str(answered), str(waiting)]
            for label, raised, answered, waiting in series
        ],
    )
    context.emit(
        {
            "months": [
                {
                    "month": label,
                    "raised": raised,
                    "answered": answered,
                    "waiting_cents": waiting.cents,
                }
                for label, raised, answered, waiting in series
            ]
        },
        body,
    )


@report.command("dispute-owners")
@period_options
@click.pass_obj
def dispute_owners(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """Who queries, how much of their money is waiting, and how long their queries stand.

    One owner who disputes every bill is a conversation; a marina where everybody does is a
    pricing problem, and the days say whether the office answers quickly.
    """
    period = period_from_options(month, start, end)
    found = build_dispute_report(context.connection, period)
    rows = disputes_by_owner(found)
    body = (
        table(
            ["owner", "queries", "waiting", "average days"],
            [[name, str(count), str(waiting), str(days)] for name, count, waiting, days in rows],
        )
        if rows
        else "no invoice was under dispute in that window"
    )
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "owners": [
                {
                    "owner": name,
                    "queries": count,
                    "waiting_cents": waiting.cents,
                    "average_days": days,
                }
                for name, count, waiting, days in rows
            ],
        },
        body,
    )


@report.command("disputes")
@period_options
@click.pass_obj
def disputes(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """What is under dispute, what was answered, and how long the money sat still.

    A dispute stops the fee and the reminders, so an invoice left under dispute is money the
    marina decided not to chase until somebody reads it. The list is that money, with the days
    each query has stood.
    """
    period = period_from_options(month, start, end)
    found = build_dispute_report(context.connection, period)
    body = (
        table(
            ["raised", "invoice", "owner", "outstanding", "days", "answered"],
            [
                [
                    row.raised_on.isoformat(),
                    row.invoice_number,
                    row.owner_name,
                    str(row.outstanding),
                    str(row.days_open(period.end)),
                    row.lifted_on.isoformat() if row.lifted_on else "still open",
                ]
                for row in found.rows
            ],
        )
        if found.rows
        else "no invoice was under dispute in that window"
    )
    footer = (
        f"{len(found.open_now)} still open, {found.money_waiting} waiting; "
        f"{len(found.lifted)} answered in the window"
    )
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "disputes": [
                {
                    "invoice": row.invoice_number,
                    "owner": row.owner_name,
                    "reason": row.reason,
                    "raised_on": row.raised_on.isoformat(),
                    "lifted_on": row.lifted_on.isoformat() if row.lifted_on else None,
                    "days_open": row.days_open(period.end),
                    "outstanding_cents": row.outstanding.cents,
                }
                for row in found.rows
            ],
            "open": len(found.open_now),
            "answered": len(found.lifted),
            "waiting_cents": found.money_waiting.cents,
        },
        body + "\n" + footer,
    )
