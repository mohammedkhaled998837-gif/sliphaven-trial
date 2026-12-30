"""Berths using far more than they ever did."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.power_spikes import SPIKE_RATIO, build_spike_report


@report.command("power-spikes")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.option(
    "--ratio",
    default=SPIKE_RATIO,
    show_default=True,
    type=click.FloatRange(1.5, 50.0),
    help="How many times its own median counts as a spike.",
)
@click.pass_obj
def power_spikes(context: AppContext, as_of: date | None, ratio: float) -> None:
    """Berths whose latest reading is far out of line with their own history.

    A berth reading four times its usual is a heater left on or a meter failing, and the two look
    the same until somebody looks. The report compares each berth with itself rather than with the
    marina, so a quiet month next door cannot hide a spike, and puts the biggest jumps first.
    """
    today = as_of or context.clock.today()
    found = build_spike_report(context.connection, on=today, ratio=ratio)
    body = (
        table(
            ["berth", "dock", "read", "kwh", "usual", "times"],
            [
                [
                    row.berth_code,
                    row.dock_code,
                    row.read_on.isoformat(),
                    str(row.kwh),
                    f"{row.usual_kwh:.1f}",
                    f"{row.ratio:.2f}x",
                ]
                for row in found.rows
            ],
        )
        if found.rows
        else f"no berth read out of line across {found.checked} with enough history to judge"
    )
    context.emit(
        {
            "on": today.isoformat(),
            "ratio": ratio,
            "checked": found.checked,
            "count": found.count,
            "spikes": [
                {
                    "berth": row.berth_id,
                    "code": row.berth_code,
                    "dock": row.dock_code,
                    "read_on": row.read_on.isoformat(),
                    "kwh": row.kwh,
                    "usual_kwh": row.usual_kwh,
                    "ratio": row.ratio,
                    "readings": row.readings,
                }
                for row in found.rows
            ],
        },
        body,
    )
