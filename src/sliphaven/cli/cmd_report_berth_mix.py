"""What a metre of berth earns, class by class."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, listing, period_from_options, period_options
from sliphaven.cli.report_group import report


@report.command("berth-mix")
@period_options
@click.pass_obj
def berth_mix(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """Revenue per berth class against the water that class occupies.

    The dock is priced by size, and the sizes are not priced in proportion to the water they take.
    This puts the money and the metres in the same row, so a class earning less per metre than the
    one below it is a number rather than an argument.
    """
    from sliphaven.domain.reports.berth_mix import build_berth_mix as build

    period = period_from_options(month, start, end)
    found = build(context.connection, period)
    body = listing(
        ["class", "berths", "metres", "invoices", "billed", "per metre"],
        [
            [
                row.berth_class.value,
                str(row.berths),
                f"{row.metres:.1f}",
                str(row.invoices),
                str(row.billed),
                str(row.per_metre),
            ]
            for row in found.rows
        ],
        "no berth is in the yard",
        footer=f"{found.billed} over {found.metres:.1f} m, {found.per_metre} per metre",
    )
    context.emit(
        {
            "period": str(period),
            "billed_cents": found.billed.cents,
            "metres": str(found.metres),
            "per_metre_cents": found.per_metre.cents,
            "classes": [
                {
                    "class": row.berth_class.value,
                    "berths": row.berths,
                    "metres": str(row.metres),
                    "invoices": row.invoices,
                    "billed_cents": row.billed.cents,
                    "per_metre_cents": row.per_metre.cents,
                }
                for row in found.rows
            ],
        },
        body,
    )
