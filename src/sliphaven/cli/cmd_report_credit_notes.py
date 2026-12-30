"""Money the marina took off a bill, and why."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, listing, period_from_options, period_options
from sliphaven.cli.report_group import report


@report.command("credit-notes")
@period_options
@click.pass_obj
def credit_notes(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """Credit notes raised in a period, with what each reason came to.

    A credit note reduces the debt before anybody pays it, so it is neither a write-off nor a
    refund. Grouping by the reason the office typed says what the marina keeps giving away.
    """
    from sliphaven.domain.reports.credit_notes import build_credit_note_report

    period = period_from_options(month, start, end)
    found = build_credit_note_report(context.connection, period)
    by_reason = found.by_reason()
    body = listing(
        ["issued", "note", "invoice", "owner", "amount", "reason"],
        [
            [
                row.issued_on.isoformat(),
                row.number,
                row.invoice_number,
                row.owner_name,
                str(row.amount),
                row.reason,
            ]
            for row in found.rows
        ],
        "no credit note was raised in that period",
        footer=f"{found.count} note(s), {found.total} taken off bills",
    )
    context.emit(
        {
            "period": str(period),
            "count": found.count,
            "total_cents": found.total.cents,
            "by_reason": {reason: amount.cents for reason, amount in by_reason.items()},
            "notes": [
                {
                    "note": row.number,
                    "invoice": row.invoice_number,
                    "owner": row.owner_name,
                    "amount_cents": row.amount.cents,
                    "reason": row.reason,
                    "issued_on": row.issued_on.isoformat(),
                }
                for row in found.rows
            ],
        },
        body,
    )
