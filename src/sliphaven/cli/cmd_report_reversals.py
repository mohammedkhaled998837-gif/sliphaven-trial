"""Payments the marina took back, and what they left behind."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import (
    AppContext,
    percent,
    period_from_options,
    period_options,
    table,
)
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.reversals import (
    build_reversal_report,
    reversal_series,
    reversals_by_owner,
)


@report.command("reversals")
@period_options
@click.pass_obj
def reversals(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """Payments taken back in a period, with the reason and what the invoice owes again.

    A bounced cheque and a chargeback are the same event to the books, and a run of them is a
    question about how the desk takes money, so the list carries the day, the owner, the amount, the
    method and how long the money sat there before it came back.
    """
    period = period_from_options(month, start, end)
    found = build_reversal_report(context.connection, period)
    body = table(
        ["reversed", "invoice", "owner", "amount", "method", "held", "reason"],
        [
            [
                row.reversed_on.isoformat(),
                row.invoice_number,
                row.owner_name,
                str(row.amount),
                row.method,
                f"{row.days_held}d",
                row.reason,
            ]
            for row in found.rows
        ],
    )
    slowest = found.slowest
    footer = (
        f"{found.count} payment(s) taken back: {found.total}; {found.reopened_money} owed again"
    )
    if slowest is not None:
        footer += f"; longest held {slowest.days_held}d on {slowest.invoice_number}"
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "count": found.count,
            "total_cents": found.total.cents,
            "reopened_cents": found.reopened_money.cents,
            "by_method": {method: amount.cents for method, amount in found.by_method().items()},
            "payments": [
                {
                    "payment_id": row.payment_id,
                    "invoice": row.invoice_number,
                    "owner": row.owner_name,
                    "amount_cents": row.amount.cents,
                    "method": row.method,
                    "received_on": row.received_on.isoformat(),
                    "reversed_on": row.reversed_on.isoformat(),
                    "days_held": row.days_held,
                    "reason": row.reason,
                    "outstanding_cents": row.outstanding.cents,
                    "reopened": row.reopened,
                }
                for row in found.rows
            ],
        },
        body + f"\n{footer}",
    )


@report.command("reversal-trend")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the series covers, ending with this one.",
)
@click.pass_obj
def reversal_trend(context: AppContext, months: int) -> None:
    """Money taken back each month beside what was banked, and the share it comes to.

    One bounced cheque is an event. A share that climbs month after month says the desk is taking
    money it cannot keep, which is worth catching before the season's cash is counted on.
    """
    from sliphaven.periods import month_bounds

    today = context.clock.today()
    series = reversal_series(
        context.connection, months=months, ending=month_bounds(today.year, today.month)
    )
    body = table(
        ["month", "reversals", "taken back", "banked", "share"],
        [
            [
                month.label,
                str(month.count),
                str(month.reversed_money),
                str(month.banked),
                percent(month.share),
            ]
            for month in series
        ],
    )
    worst = max(series, key=lambda month: month.share, default=None)
    footer = (
        "no reversal in the window"
        if worst is None or worst.count == 0
        else (f"worst month {worst.label}: {percent(worst.share)} of what was banked")
    )
    context.emit(
        {
            "months": [
                {
                    "month": month.label,
                    "count": month.count,
                    "reversed_cents": month.reversed_money.cents,
                    "banked_cents": month.banked.cents,
                    "share": str(month.share),
                }
                for month in series
            ],
            "worst": None if worst is None else worst.label,
        },
        body + f"\n{footer}",
    )


@report.command("reversal-owners")
@period_options
@click.pass_obj
def reversal_owners(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """Who the money keeps coming back from, with the share of what they paid.

    One owner's cheque bouncing twice is a conversation about how they pay; the share says whether
    it is a habit or an accident, so what they paid in the window sits beside what came back.
    """
    period = period_from_options(month, start, end)
    rows = reversals_by_owner(context.connection, period)
    body = (
        table(
            ["owner", "reversals", "taken back", "paid", "share"],
            [
                [
                    row.owner_name,
                    str(row.count),
                    str(row.taken_back),
                    str(row.paid),
                    percent(row.share),
                ]
                for row in rows
            ],
        )
        if rows
        else "no payment was taken back in that window"
    )
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "owners": [
                {
                    "owner": row.owner_name,
                    "count": row.count,
                    "taken_back_cents": row.taken_back.cents,
                    "paid_cents": row.paid.cents,
                    "share": str(row.share),
                }
                for row in rows
            ],
        },
        body,
    )
