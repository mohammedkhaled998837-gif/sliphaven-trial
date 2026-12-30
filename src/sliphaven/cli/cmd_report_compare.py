"""One month against the same month a year earlier."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, listing, period_from_options, period_options
from sliphaven.cli.report_group import report


@report.command("compare")
@period_options
@click.option(
    "--against",
    default=None,
    type=DateParam(),
    help="The month to compare with, as its first day. Defaults to a year earlier.",
)
@click.pass_obj
def compare(
    context: AppContext,
    month: str | None,
    start: date | None,
    end: date | None,
    against: date | None,
) -> None:
    """Billed, collected, revenue and occupancy against the same month a year earlier.

    A month on its own says little: May that billed less than last May is a different fact from May
    that billed less than April.
    """
    from sliphaven.domain.reports.compare import build_compare_report, same_month_last_year
    from sliphaven.periods import month_bounds

    period = period_from_options(month, start, end)
    if against is not None:
        earlier = month_bounds(against.year, against.month)
    else:
        earlier = same_month_last_year(period)
    found = build_compare_report(context.connection, context.clock, period, earlier)
    body = listing(
        ["measure", "this window", "the one before", "change", "share"],
        [
            [
                measure.name,
                str(measure.this_year),
                str(measure.last_year),
                str(measure.change),
                f"{measure.share:+.1%}",
            ]
            for measure in found.measures
        ]
        + [
            [
                "occupied berth-days",
                str(found.occupied_days),
                str(found.occupied_days_last),
                f"{found.occupied_days - found.occupied_days_last:+d}",
                "",
            ]
        ],
        "no measure moved",
        footer=f"{found.this} against {found.last}",
    )
    context.emit(
        {
            "this": str(found.this),
            "last": str(found.last),
            "measures": [
                {
                    "measure": measure.name,
                    "this_cents": measure.this_year.cents,
                    "last_cents": measure.last_year.cents,
                    "change_cents": measure.change.cents,
                    "share": measure.share,
                }
                for measure in found.measures
            ],
            "occupied_days": found.occupied_days,
            "occupied_days_last": found.occupied_days_last,
        },
        body,
    )
