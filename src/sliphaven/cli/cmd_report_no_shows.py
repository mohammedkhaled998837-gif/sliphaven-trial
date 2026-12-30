"""Bookings that never arrived."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, listing, period_from_options, period_options
from sliphaven.cli.report_group import report


@report.command("no-shows")
@period_options
@click.pass_obj
def no_shows(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """Bookings that never arrived, with the nights they held and what was charged.

    A no-show is not a cancellation: the berth was held for a boat that did not come, and the
    first night was charged. Reading them together is how the office knows whether the charge is
    doing its job.
    """
    from sliphaven.domain.reports.no_shows import build_no_show_report

    period = period_from_options(month, start, end)
    found = build_no_show_report(context.connection, period)
    body = listing(
        ["recorded", "due", "nights booked", "nights lost", "charged", "invoice"],
        [
            [
                row.on.isoformat(),
                row.due.isoformat() if row.due is not None else "-",
                str(row.nights_booked),
                str(row.nights_lost),
                str(row.charged),
                row.invoice_number or "-",
            ]
            for row in found.rows
        ],
        "no booking was missed in that period",
        footer=(
            f"{found.count} no-show(s), {found.nights_lost} night(s) lost, {found.charged} charged"
        ),
    )
    context.emit(
        {
            "period": str(period),
            "count": found.count,
            "nights_lost": found.nights_lost,
            "charged_cents": found.charged.cents,
            "no_shows": [
                {
                    "stay": row.stay_id,
                    "recorded_on": row.on.isoformat(),
                    "due": row.due.isoformat() if row.due is not None else None,
                    "nights_booked": row.nights_booked,
                    "nights_lost": row.nights_lost,
                    "charged_cents": row.charged.cents,
                    "invoice": row.invoice_number,
                    "actor": row.actor,
                }
                for row in found.rows
            ],
        },
        body,
    )
