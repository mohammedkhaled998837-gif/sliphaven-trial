"""What happened to the boats that joined the waiting list."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, listing, percent, period_from_options, period_options
from sliphaven.cli.report_group import report


@report.command("waitlist-funnel")
@period_options
@click.pass_obj
def waitlist_funnel(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """How many waiting entries were offered, placed or withdrawn in a period.

    A waiting list that fills and never empties is a list of people the marina disappointed quietly.
    The funnel says whether the list converts or only grows.
    """
    from sliphaven.domain.reports.waitlist_funnel import build_funnel_report

    period = period_from_options(month, start, end)
    found = build_funnel_report(context.connection, context.clock, period)
    body = listing(
        ["measure", "count"],
        [
            ["offered", str(found.offered_in_period)],
            ["placed", str(found.placed_in_period)],
            ["withdrawn", str(found.withdrawn_in_period)],
            ["still waiting", str(found.funnel.waiting)],
            *[[f"waiting for {name}", str(count)] for name, count in found.by_class],
        ],
        "the waiting list is empty",
        footer=(f"{found.funnel.waiting} waiting, conversion {percent(found.funnel.conversion)}"),
    )
    context.emit(
        {
            "period": str(period),
            "offered": found.offered_in_period,
            "placed": found.placed_in_period,
            "withdrawn": found.withdrawn_in_period,
            "waiting": found.funnel.waiting,
            "conversion": str(found.funnel.conversion),
            "by_class": dict(found.by_class),
        },
        body,
    )
