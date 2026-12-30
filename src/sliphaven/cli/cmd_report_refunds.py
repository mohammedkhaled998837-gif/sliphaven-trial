"""Money handed back to owners in a window, with the reason on each line."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, period_from_options, period_options, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.refunds import build_refunds, refund_series


@report.command("refunds")
@period_options
@click.pass_obj
def refunds(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """What the marina handed back, by channel and by reason.

    The takings report says what came in; this says what went out again. A season with the
    same refund every week is a berth that should not have been sold, not a run of bad luck.
    """
    period = period_from_options(month, start, end)
    found = build_refunds(context.connection, period)
    body = (
        table(
            ["refunded", "invoice", "owner", "amount", "method", "reason"],
            [
                [
                    row.refunded_on.isoformat(),
                    row.invoice_number,
                    row.owner_name,
                    str(row.amount),
                    row.method,
                    row.reason,
                ]
                for row in found.rows
            ],
        )
        if found.rows
        else "no money was handed back in that window"
    )
    lines = [body]
    for method, amount in found.by_method().items():
        lines.append(f"  {method}: {amount}")
    for reason, amount in found.by_reason().items():
        lines.append(f"  {reason}: {amount}")
    lines.append(
        f"{period.start.isoformat()} to {period.end.isoformat()}: "
        f"{len(found.rows)} refund(s) to {found.owners} owner(s), {found.total} back"
    )
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "refunds": [
                {
                    "refunded_on": row.refunded_on.isoformat(),
                    "invoice": row.invoice_number,
                    "owner": row.owner_name,
                    "amount_cents": row.amount.cents,
                    "method": row.method,
                    "reason": row.reason,
                }
                for row in found.rows
            ],
            "by_method_cents": {
                method: amount.cents for method, amount in found.by_method().items()
            },
            "by_reason_cents": {
                reason: amount.cents for reason, amount in found.by_reason().items()
            },
            "owners": found.owners,
            "count": len(found.rows),
            "total_cents": found.total.cents,
        },
        "\n".join(lines),
    )


@report.command("refund-trend")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the series covers, ending with this one.",
)
@click.pass_obj
def refund_trend(context: AppContext, months: int) -> None:
    """What the marina handed back each month, and how many refunds that was."""
    from sliphaven.periods import month_bounds

    today = context.clock.today()
    series = refund_series(
        context.connection, months=months, ending=month_bounds(today.year, today.month)
    )
    body = table(
        ["month", "refunds", "given back"],
        [[label, str(len(found.rows)), str(found.total)] for label, found in series],
    )
    context.emit(
        {
            "months": [
                {
                    "month": label,
                    "count": len(found.rows),
                    "total_cents": found.total.cents,
                }
                for label, found in series
            ]
        },
        body,
    )
