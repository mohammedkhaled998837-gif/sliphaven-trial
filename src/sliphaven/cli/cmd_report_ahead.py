"""The days ahead: the morning board and the weeks after it."""

from __future__ import annotations

from datetime import date, timedelta

import click

from sliphaven.cli.kit import AppContext, DateParam, listing, percent
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.day_board import build_day_board
from sliphaven.domain.reports.forecast import build_forecast
from sliphaven.periods import DateRange
from sliphaven.spec.entities import Stay
from sliphaven.store.repositories import resolve


@report.command("forecast")
@click.option("--from", "start", default=None, type=DateParam(), help="Defaults to today.")
@click.option("--weeks", default=8, show_default=True, type=int, help="How far ahead to look.")
@click.pass_obj
def forecast(context: AppContext, start: date | None, weeks: int) -> None:
    """How full the marina will be, week by week."""
    if weeks < 1:
        raise click.BadParameter("--weeks has to be at least one")
    first = start or context.clock.today()
    period = DateRange(first, first + timedelta(days=7 * weeks))
    result = build_forecast(context.connection, context.clock, period)
    body = listing(
        ["week", "from", "to", "booked", "capacity", "utilisation", "free"],
        [
            [
                str(index),
                week.period.start.isoformat(),
                week.period.end.isoformat(),
                str(week.occupied_days),
                str(week.capacity_days),
                percent(week.utilisation),
                str(week.free_days),
            ]
            for index, week in enumerate(result.weeks, start=1)
        ],
        "nothing to forecast",
        footer=f"overall {percent(result.utilisation)} of {result.capacity_days} berth-days",
    )
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "utilisation": str(result.utilisation),
            "busiest_week": result.busiest.period.start.isoformat() if result.busiest else None,
            "weeks": [
                {
                    "from": week.period.start.isoformat(),
                    "to": week.period.end.isoformat(),
                    "occupied_days": week.occupied_days,
                    "capacity_days": week.capacity_days,
                    "utilisation": str(week.utilisation),
                    "free_days": week.free_days,
                }
                for week in result.weeks
            ],
            "by_class": {
                berth_class.value: {"occupied_days": occupied, "capacity_days": capacity}
                for berth_class, (occupied, capacity) in result.by_class.items()
            },
        },
        body,
    )


@report.command("day")
@click.option("--on", "day", default=None, type=DateParam(), help="Defaults to today.")
@click.pass_obj
def day_board(context: AppContext, day: date | None) -> None:
    """The board for one day: arrivals, departures, berths free and work due."""
    on = day or context.clock.today()
    board = build_day_board(context.connection, context.clock, on, context.fit_policy)
    codes = resolve.place_codes(context.connection, context.clock)
    lines = [
        f"{on.isoformat()}: {len(board.arriving)} arriving, {len(board.leaving)} leaving, "
        f"{len(board.in_house)} afloat, {len(board.free_tonight)} berths free tonight, "
        f"{len(board.work_due)} jobs due, {len(board.papers_due)} papers running out"
    ]
    for stay in board.arriving:
        lines.append(f"  in  {stay.id} on berth {codes[stay.berth_id]}")
    for stay in board.leaving:
        lines.append(f"  out {stay.id} from berth {codes[stay.berth_id]}")
    for order in board.work_due:
        lines.append(f"  work {order.id} due {order.due_on}: {order.summary}")
    for vessel_name, kind, expires_on in board.papers_due:
        lines.append(f"  paper {vessel_name}: {kind} expires {expires_on}")
    context.emit(
        {
            "day": on.isoformat(),
            "arriving": [_stay_payload(stay) for stay in board.arriving],
            "leaving": [_stay_payload(stay) for stay in board.leaving],
            "in_house": [_stay_payload(stay) for stay in board.in_house],
            "free_tonight": [berth.code for berth in board.free_tonight],
            "work_due": [
                {
                    "id": order.id,
                    "summary": order.summary,
                    "due_on": order.due_on.isoformat() if order.due_on else None,
                }
                for order in board.work_due
            ],
            "papers_due": [
                {"vessel": vessel_name, "kind": kind, "expires_on": expires_on.isoformat()}
                for vessel_name, kind, expires_on in board.papers_due
            ],
        },
        "\n".join(lines),
    )


def _stay_payload(stay: Stay) -> dict[str, object]:
    return {
        "id": stay.id,
        "berth_id": stay.berth_id,
        "owner_id": stay.owner_id,
        "vessel_id": stay.vessel_id,
        "arrival": stay.period.start.isoformat(),
        "departure": stay.period.end.isoformat(),
        "status": stay.status.value,
    }
