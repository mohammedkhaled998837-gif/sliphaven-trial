"""Berths promised to somebody who has not signed, and what the promise is worth."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.holds import build_holds_report, build_outcome_report


@report.command("holds")
@click.option("--on", "as_of", default=None, type=DateParam(), help="Answer for this day.")
@click.pass_obj
def holds(context: AppContext, as_of: date | None) -> None:
    """Every hold still standing, with what its days would have earned.

    A hold is a favour that costs money: the berth cannot be let while it is held, so every day on
    it is a day the marina could have earned. The figure is the class's own monthly tariff turned
    into a day, and holds running out this week are marked, because those are the phone calls.
    """
    today = as_of or context.clock.today()
    found = build_holds_report(context.connection, on=today)
    body = (
        table(
            ["berth", "class", "held for", "until", "days", "worth"],
            [
                [
                    row.berth_code,
                    row.berth_class,
                    row.holder,
                    row.until.isoformat(),
                    str(row.days),
                    str(row.worth) + (" (expiring)" if row.expiring else ""),
                ]
                for row in found.rows
            ],
        )
        if found.rows
        else "no berth is being held for anybody"
    )
    if found.rows:
        body += f"\n{found.count} berth(s) held, {found.worth} of berth-days promised"
    context.emit(
        {
            "on": today.isoformat(),
            "count": found.count,
            "worth_cents": found.worth.cents,
            "expiring": [row.hold_id for row in found.expiring],
            "by_dock": found.by_dock(),
            "holds": [
                {
                    "hold": row.hold_id,
                    "berth": row.berth_id,
                    "berth_code": row.berth_code,
                    "class": row.berth_class,
                    "holder": row.holder,
                    "contact": row.contact,
                    "from": row.from_date.isoformat(),
                    "until": row.until.isoformat(),
                    "days": row.days,
                    "days_left": row.days_left,
                    "daily_rate_cents": row.daily_rate.cents,
                    "worth_cents": row.worth.cents,
                }
                for row in found.rows
            ],
        },
        body,
    )


@report.command("hold-outcomes")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def hold_outcomes(context: AppContext, start: date, end: date) -> None:
    """What became of the holds that ended in a window, and how many turned into bookings.

    A hold is only worth the afternoon it costs if the prospect turns up, and the yard has no way of
    knowing which promises it keeps without counting them. A booking is a stay or a contract that
    started on the same berth inside the week after the hold ended, which is the shape a converted
    hold actually takes: the survey on Thursday, the boat in on Saturday.
    """
    found = build_outcome_report(context.connection, start=start, end=end)
    body = (
        table(
            ["berth", "held for", "ended", "how", "booked"],
            [
                [
                    row.berth_code,
                    row.holder,
                    row.ended_on.isoformat(),
                    "let go" if row.released else "ran out",
                    "never" if row.booked_on is None else row.booked_on.isoformat(),
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.ended} hold(s) ended, {found.booked} became a booking ({found.rate:g}%),"
        f" {found.let_go} let go before their day"
        if found.rows
        else f"no hold ended between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "ended": found.ended,
            "booked": found.booked,
            "let_go": found.let_go,
            "rate": found.rate,
            "holds": [
                {
                    "id": row.hold_id,
                    "berth": row.berth_code,
                    "holder": row.holder,
                    "ended_on": row.ended_on.isoformat(),
                    "released": row.released,
                    "booked_on": None if row.booked_on is None else row.booked_on.isoformat(),
                }
                for row in found.rows
            ],
        },
        body,
    )
