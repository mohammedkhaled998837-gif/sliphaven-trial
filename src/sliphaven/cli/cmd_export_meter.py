"""The meter's corrections as a sheet the office can read against the readings."""

from __future__ import annotations

from pathlib import Path

import click

from sliphaven.cli.cmd_export import export
from sliphaven.cli.csvout import write_csv
from sliphaven.cli.kit import AppContext
from sliphaven.domain.reports.corrections import build_correction_report, water_corrections
from sliphaven.periods import month_bounds, parse_month


@export.command("meter-corrections")
@click.option("--month", default=None, help="Month to export, as YYYY-MM. Defaults to this one.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def meter_corrections_export(context: AppContext, month: str | None, destination: str) -> None:
    """Write the readings corrected in a month, one row per correction.

    The sheet carries the day the reading was taken as well as the day it was corrected, because the
    question an office asks about a corrected figure is which bills were raised in between.
    """
    today = context.clock.today()
    period = parse_month(month) if month else month_bounds(today.year, today.month)
    found = build_correction_report(context.connection, period)
    written = write_csv(
        Path(destination),
        [
            "corrected",
            "read_on",
            "berth",
            "agreement",
            "was_kwh",
            "now_kwh",
            "moved_kwh",
            "moved_bill",
            "reason",
        ],
        [
            [
                row.corrected_on.isoformat(),
                row.read_on.isoformat(),
                row.berth_code,
                row.agreement,
                f"{row.was / 1000:.3f}",
                f"{row.now / 1000:.3f}",
                f"{row.difference / 1000:.3f}",
                str(row.rebilled) if row.reached_a_bill else "",
                row.reason,
            ]
            for row in found.rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "month": period.start.strftime("%Y-%m"),
            "moved": found.moved,
            "rebilled_cents": found.rebilled.cents,
        },
        f"{written} correction(s), {found.moved / 1000:.3f} {found.unit} moved,"
        f" written to {destination}",
    )


@export.command("water-corrections")
@click.option("--month", default=None, help="Month to export, as YYYY-MM. Defaults to this one.")
@click.option("--out", "destination", required=True, type=click.Path(path_type=str))
@click.pass_obj
def water_corrections_export(context: AppContext, month: str | None, destination: str) -> None:
    """Write the water readings corrected in a month, one row per correction."""
    today = context.clock.today()
    period = parse_month(month) if month else month_bounds(today.year, today.month)
    found = water_corrections(context.connection, period)
    written = write_csv(
        Path(destination),
        [
            "corrected",
            "read_on",
            "berth",
            "agreement",
            "was_litres",
            "now_litres",
            "moved_litres",
            "moved_bill",
            "reason",
        ],
        [
            [
                row.corrected_on.isoformat(),
                row.read_on.isoformat(),
                row.berth_code,
                row.agreement,
                str(row.was),
                str(row.now),
                str(row.difference),
                str(row.rebilled) if row.reached_a_bill else "",
                row.reason,
            ]
            for row in found.rows
        ],
    )
    context.emit(
        {
            "path": str(Path(destination).expanduser()),
            "rows": written,
            "month": period.start.strftime("%Y-%m"),
            "moved_litres": found.moved,
            "rebilled_cents": found.rebilled.cents,
        },
        f"{written} water correction(s), {found.moved} litres moved, written to {destination}",
    )
