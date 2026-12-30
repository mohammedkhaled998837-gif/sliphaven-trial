"""The late fees the office decided not to keep, and what it said at the time."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, period_from_options, period_options, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.late_fees import (
    build_waiver_report,
    fee_series,
    waiver_series,
)


@report.command("fee-waivers")
@period_options
@click.pass_obj
def fee_waivers(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """Late fees given back in a period, with the reason on each line.

    A waiver is a decision about a person, so the list is read by the office rather than by the
    accountant: a season of the same reason says something about the berths, and a season of
    goodwill says something about the office.
    """
    period = period_from_options(month, start, end)
    found = build_waiver_report(context.connection, period)
    body = (
        table(
            ["waived", "invoice", "owner", "amount", "reason"],
            [
                [
                    row.waived_on.isoformat(),
                    row.invoice_number,
                    row.owner_name,
                    str(row.amount),
                    row.reason,
                ]
                for row in found.rows
            ],
        )
        if found.rows
        else "no late fee was waived in that period"
    )
    lines = [body]
    for reason, amount in found.by_reason().items():
        lines.append(f"  {reason}: {amount}")
    lines.append(
        f"{period.start.isoformat()} to {period.end.isoformat()}: "
        f"{len(found.rows)} waiver(s), {found.total} given back"
    )
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "waivers": [
                {
                    "waived_on": row.waived_on.isoformat(),
                    "invoice": row.invoice_number,
                    "owner": row.owner_name,
                    "amount_cents": row.amount.cents,
                    "reason": row.reason,
                }
                for row in found.rows
            ],
            "by_reason_cents": {
                reason: amount.cents for reason, amount in found.by_reason().items()
            },
            "count": len(found.rows),
            "total_cents": found.total.cents,
        },
        "\n".join(lines),
    )


@report.command("waiver-trend")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the series covers, ending with this one.",
)
@click.pass_obj
def waiver_trend(context: AppContext, months: int) -> None:
    """What the office gave back in late fees each month."""
    from sliphaven.periods import month_bounds

    today = context.clock.today()
    series = waiver_series(
        context.connection, months=months, ending=month_bounds(today.year, today.month)
    )
    body = table(
        ["month", "waivers", "given back"],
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


@report.command("fee-trend")
@click.option("--month", default=None, help="Last month of the window, as YYYY-MM.")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the series covers, ending with that month.",
)
@click.pass_obj
def fee_trend(context: AppContext, month: str | None, months: int) -> None:
    """Late fees month by month: charged, waived, and what the marina kept."""
    from sliphaven.periods import month_bounds, parse_month

    today = context.clock.today()
    ending = parse_month(month) if month else month_bounds(today.year, today.month)
    series = fee_series(context.connection, months=months, ending=ending)
    body = table(
        ["month", "fees", "charged", "waived", "kept"],
        [
            [
                row.month,
                str(row.invoices),
                str(row.charged),
                str(row.waived),
                str(row.standing),
            ]
            for row in series
        ],
    )
    context.emit(
        {
            "months": [
                {
                    "month": row.month,
                    "invoices": row.invoices,
                    "charged_cents": row.charged.cents,
                    "waived_cents": row.waived.cents,
                    "kept_cents": row.standing.cents,
                }
                for row in series
            ]
        },
        body,
    )
