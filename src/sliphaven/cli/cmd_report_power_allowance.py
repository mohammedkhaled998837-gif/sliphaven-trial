"""What each berth drew against the allowance its tariff includes."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, listing, period_from_options, period_options
from sliphaven.cli.report_group import report


@report.command("power-allowance")
@period_options
@click.option("--over-only", is_flag=True, help="Only the berths that went past their allowance.")
@click.pass_obj
def power_allowance(
    context: AppContext,
    month: str | None,
    start: date | None,
    end: date | None,
    over_only: bool,
) -> None:
    """Each berth's draw against the allowance its own tariff includes.

    A berth that stays inside its allowance all season has a generous tariff; a berth that never
    does has an allowance that is decoration. The same list answers both.
    """
    from sliphaven.domain.reports.power import power_allowance as build

    period = period_from_options(month, start, end)
    rows = build(context.connection, period)
    shown = [row for row in rows if not row.within_allowance] if over_only else rows
    body = listing(
        ["berth", "metered kWh", "allowance kWh", "over kWh"],
        [
            [
                row.berth_code,
                f"{row.metered_kwh_milli / 1000:.3f}",
                f"{row.included_kwh_milli / 1000:.3f}",
                f"{row.over_kwh_milli / 1000:.3f}",
            ]
            for row in shown
        ],
        "no berth went past its allowance" if over_only else "no meter was read in that period",
        footer=(
            f"{len(shown)} berth(s), "
            f"{sum(row.over_kwh_milli for row in rows) / 1000:.3f} kWh past the allowances"
        ),
    )
    context.emit(
        {
            "period": str(period),
            "over_kwh_milli": sum(row.over_kwh_milli for row in rows),
            "over_count": len([row for row in rows if not row.within_allowance]),
            "berths": [
                {
                    "berth": row.berth_code,
                    "metered_kwh_milli": row.metered_kwh_milli,
                    "included_kwh_milli": row.included_kwh_milli,
                    "over_kwh_milli": row.over_kwh_milli,
                }
                for row in shown
            ],
        },
        body,
    )
