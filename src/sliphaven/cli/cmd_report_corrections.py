"""Readings somebody said were keyed wrong, and how far the figure moved."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import (
    AppContext,
    percent,
    period_from_options,
    period_options,
    table,
)
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.corrections import (
    build_correction_report,
    correction_series,
    water_corrections,
)


def _shown(amount: int, unit: str) -> str:
    """A figure as the list prints it: kilowatt hours to three places, litres whole."""
    return f"{amount / 1000:.3f}" if unit == "kWh" else str(amount)


@report.command("meter-corrections")
@period_options
@click.pass_obj
def meter_corrections(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """Readings corrected in a period, with both figures, the berth and the reason.

    A correction is a small event with a long tail: every bill raised after it carries the
    difference. A season of them is a question about how readings are taken, so the list carries the
    reason and the berth rather than only the total.
    """
    period = period_from_options(month, start, end)
    found = build_correction_report(context.connection, period)
    body = (
        table(
            [
                "corrected",
                "read on",
                "berth",
                "agreement",
                "was kWh",
                "now kWh",
                "moved",
                "moved bill",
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
        if found.rows
        else "no reading was corrected in that window"
    )
    biggest = found.biggest
    footer = f"{found.count} reading(s) corrected, {found.moved} kWh moved"
    if found.rebilled_count:
        footer += f"; {found.rebilled_count} moved a bill by {found.rebilled}"
    if biggest is not None:
        footer += f"; largest on {biggest.berth_code} ({biggest.difference} kWh)"
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "count": found.count,
            "moved": found.moved,
            "unit": found.unit,
            "overstated": len(found.overstated),
            "rebilled_cents": found.rebilled.cents,
            "rebilled_count": found.rebilled_count,
            "by_berth_kwh_milli": found.by_berth(),
            "readings": [
                {
                    "reading_id": row.reading_id,
                    "berth": row.berth_code,
                    "agreement": row.agreement,
                    "read_on": row.read_on.isoformat(),
                    "corrected_on": row.corrected_on.isoformat(),
                    "was": row.was,
                    "now": row.now,
                    "difference": row.difference,
                    "unit": row.unit,
                    "reason": row.reason,
                    "actor": row.actor,
                    "rebilled_cents": row.rebilled.cents,
                }
                for row in found.rows
            ],
        },
        body + f"\n{footer}",
    )


@report.command("water-corrections")
@period_options
@click.pass_obj
def water_correction_list(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """Water readings corrected in a period, with both figures, the berth and the reason.

    The same report as the power one, over the other meter: a wrong water figure bills an owner for
    water nobody used, and the reason is what says whether the reading or the meter was at fault.
    """
    period = period_from_options(month, start, end)
    found = water_corrections(context.connection, period)
    body = (
        table(
            [
                "corrected",
                "read on",
                "berth",
                "agreement",
                "was",
                "now",
                "moved",
                "moved bill",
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
        if found.rows
        else "no water reading was corrected in that window"
    )
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "count": found.count,
            "moved": found.moved,
            "unit": found.unit,
            "rebilled_cents": found.rebilled.cents,
            "readings": [
                {
                    "reading_id": row.reading_id,
                    "berth": row.berth_code,
                    "agreement": row.agreement,
                    "read_on": row.read_on.isoformat(),
                    "corrected_on": row.corrected_on.isoformat(),
                    "was": row.was,
                    "now": row.now,
                    "difference": row.difference,
                    "reason": row.reason,
                    "actor": row.actor,
                    "rebilled_cents": row.rebilled.cents,
                }
                for row in found.rows
            ],
        },
        body,
    )


@report.command("correction-rate")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the series covers, ending with this one.",
)
@click.pass_obj
def correction_rate(context: AppContext, months: int) -> None:
    """How often power and water readings had to be corrected, month by month.

    One corrected reading is an accident. A share that stays high says the round is taken in a hurry
    or the meters are hard to read, which is a question about the round rather than about a person.
    """
    from sliphaven.domain.correction_core import POWER, WATER
    from sliphaven.periods import month_bounds

    today = context.clock.today()
    ending = month_bounds(today.year, today.month)
    power = correction_series(context.connection, months=months, ending=ending, spec=POWER)
    water = correction_series(context.connection, months=months, ending=ending, spec=WATER)
    body = table(
        [
            "month",
            "power read",
            "power corrected",
            "power share",
            "water read",
            "water corrected",
            "water share",
        ],
        [
            [
                power_row.label,
                str(power_row.taken),
                str(power_row.corrected),
                percent(power_row.share),
                str(water_row.taken),
                str(water_row.corrected),
                percent(water_row.share),
            ]
            for power_row, water_row in zip(power, water, strict=True)
        ],
    )
    context.emit(
        {
            "months": [
                {
                    "month": power_row.label,
                    "power": {
                        "taken": power_row.taken,
                        "corrected": power_row.corrected,
                        "share": str(power_row.share),
                    },
                    "water": {
                        "taken": water_row.taken,
                        "corrected": water_row.corrected,
                        "share": str(water_row.share),
                    },
                }
                for power_row, water_row in zip(power, water, strict=True)
            ]
        },
        body,
    )
