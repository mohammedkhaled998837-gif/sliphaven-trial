"""Capacity: how much of the marina could be sold, and what took it away."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import (
    AppContext,
    DateParam,
    listing,
    percent,
    period_from_options,
    period_options,
)
from sliphaven.cli.report_agreements import emit_agreements
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.lost import build_lost_report
from sliphaven.domain.reports.occupancy import build_occupancy, occupancy_series
from sliphaven.domain.reports.turnover import build_turnover_report
from sliphaven.domain.reports.unread import build_unread_report
from sliphaven.periods import DateRange
from sliphaven.store.repositories.berths import BerthRepository
from sliphaven.store.repositories.docks import DockRepository
from sliphaven.store.repositories.occupancy import OccupancyRepository


@report.command("occupancy")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def occupancy(context: AppContext, start: date, end: date) -> None:
    """Berth occupancy over a window."""
    period = DateRange(start, end)
    berths = BerthRepository(context.connection, context.clock).list_all()
    windows = OccupancyRepository(context.connection, context.clock).windows(period)
    result = build_occupancy(berths, windows, period)
    docks = {
        dock.id: dock.code for dock in DockRepository(context.connection, context.clock).list_all()
    }
    body = listing(
        ["dock", "berth", "occupied", "closed", "capacity", "utilisation"],
        [
            [
                docks.get(row.berth.dock_id, "?"),
                row.berth.code,
                str(row.occupied_days),
                str(row.closed_days),
                str(row.capacity_days),
                percent(row.utilisation),
            ]
            for row in result.rows
        ],
        "no berth was occupied in that window",
        footer=f"overall {percent(result.utilisation)} of {result.capacity_days} berth-days",
    )
    context.emit(
        {
            "period": str(period),
            "occupied_days": result.occupied_days,
            "closed_days": result.closed_days,
            "capacity_days": result.capacity_days,
            "utilisation": str(result.utilisation),
            "berths": [
                {
                    "berth": row.berth.code,
                    "occupied_days": row.occupied_days,
                    "closed_days": row.closed_days,
                    "capacity_days": row.capacity_days,
                    "utilisation": str(row.utilisation),
                }
                for row in result.rows
            ],
        },
        f"{body}\noverall {percent(result.utilisation)} of {result.capacity_days} berth-days",
    )


@report.command("occupancy-trend")
@click.option("--month", default=None, help="Last month of the window, as YYYY-MM.")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the series covers, ending with that month.",
)
@click.pass_obj
def occupancy_trend(context: AppContext, month: str | None, months: int) -> None:
    """How full the yard was, month by month."""
    from sliphaven.periods import month_bounds, parse_month

    today = context.clock.today()
    ending = parse_month(month) if month else month_bounds(today.year, today.month)
    series = occupancy_series(context.connection, context.clock, months=months, ending=ending)
    body = listing(
        ["month", "occupied berth-days", "capacity", "utilisation"],
        [
            [
                row.month,
                str(row.occupied_days),
                str(row.capacity_days),
                percent(row.utilisation),
            ]
            for row in series
        ],
        "no berth was occupied in that window",
        footer=f"{len(series)} month(s)",
    )
    context.emit(
        {
            "months": [
                {
                    "month": row.month,
                    "occupied_days": row.occupied_days,
                    "capacity_days": row.capacity_days,
                    "utilisation": str(row.utilisation),
                }
                for row in series
            ]
        },
        body,
    )


@report.command("turnover")
@period_options
@click.pass_obj
def turnover(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """How long boats stay, and how far that is from what they booked."""
    period = period_from_options(month, start, end)
    report = build_turnover_report(context.connection, period)
    body = listing(
        ["class", "stays", "booked nights", "nights used", "average", "difference"],
        [
            [
                row.berth_class.value,
                str(row.stays),
                str(row.booked_nights),
                str(row.used_nights),
                str(row.average_nights),
                f"{row.difference:+d}",
            ]
            for row in report.by_class
        ],
        "no stay left in that period",
        footer=(
            f"{report.stays} stay(s), average {report.average_nights} nights, "
            f"{report.early} left early, {report.late} stayed on"
        ),
    )
    context.emit(
        {
            "period": str(period),
            "stays": report.stays,
            "booked_nights": report.booked_nights,
            "used_nights": report.used_nights,
            "average_nights": str(report.average_nights),
            "left_early": report.early,
            "stayed_on": report.late,
            "by_class": [
                {
                    "class": row.berth_class.value,
                    "stays": row.stays,
                    "booked_nights": row.booked_nights,
                    "used_nights": row.used_nights,
                    "average_nights": str(row.average_nights),
                }
                for row in report.by_class
            ],
        },
        body,
    )


@report.command("lost")
@period_options
@click.pass_obj
def lost(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """Berth-days that could not be sold, and why."""
    period = period_from_options(month, start, end)
    report = build_lost_report(context.connection, context.clock, period)
    body = listing(
        ["cause", "berth-days"],
        [
            ["closure", str(report.lost.closed)],
            ["suspension", str(report.lost.suspended)],
        ],
        "nothing was taken off the market in that period",
        footer=(
            f"{report.lost.total} of {report.capacity_days} berth-days lost "
            f"({percent(report.share)}), {report.sellable_days} left to sell"
        ),
    )
    context.emit(
        {
            "period": str(period),
            "capacity_days": report.capacity_days,
            "closed_days": report.lost.closed,
            "suspended_days": report.lost.suspended,
            "lost_days": report.lost.total,
            "sellable_days": report.sellable_days,
            "share": str(report.share),
        },
        body,
    )


@report.command("unread")
@period_options
@click.pass_obj
def unread(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """Agreements on a berth this period with no meter reading."""
    period = period_from_options(month, start, end)
    report = build_unread_report(context.connection, period)
    emit_agreements(
        context,
        period,
        report.unread,
        empty="every agreement on a berth was read in that period",
        footer=f"{report.count} unread ({report.contracts} contract(s), {report.stays} stay(s))",
        key="unread",
    )
