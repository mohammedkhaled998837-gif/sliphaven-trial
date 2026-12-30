"""Berths whose meters have not been read."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, listing
from sliphaven.cli.report_group import report


@report.command("meter-gap")
@click.option("--on", default=None, type=DateParam(), help="The day to read the gap on.")
@click.option(
    "--days",
    default=31,
    show_default=True,
    type=click.IntRange(1, 365),
    help="How long a berth can go unread before it is listed.",
)
@click.pass_obj
def meter_gap(context: AppContext, on: date | None, days: int) -> None:
    """Running contracts whose meter has not been read, worst first.

    Power is the one charge that comes off a reading, so a month without one is a month the marina
    cannot bill for. The list is the dock's round before the month is invoiced.
    """
    from sliphaven.domain.reports.meter_gap import build_meter_gap

    day = on if on is not None else context.clock.today()
    found = build_meter_gap(context.connection, on=day, days=days)
    body = listing(
        ["berth", "owner", "last read", "days", "allowance kWh"],
        [
            [
                row.berth_code,
                row.owner_name,
                row.last_read_on.isoformat() if row.last_read_on is not None else "never",
                str(row.days_since(day)) if row.last_read_on is not None else "-",
                f"{row.included_kwh_milli / 1000:.3f}",
            ]
            for row in found.rows
        ],
        f"every meter was read in the last {days} days",
        footer=(
            f"{found.count} berth(s) unread, {len(found.never_read)} never read, "
            f"{found.included_kwh_milli / 1000:.3f} kWh of allowance unread"
        ),
    )
    context.emit(
        {
            "on": day.isoformat(),
            "days": days,
            "count": found.count,
            "never_read": len(found.never_read),
            "included_kwh_milli": found.included_kwh_milli,
            "berths": [
                {
                    "contract": row.contract_id,
                    "berth": row.berth_code,
                    "owner": row.owner_name,
                    "last_read_on": (
                        row.last_read_on.isoformat() if row.last_read_on is not None else None
                    ),
                    "days_since": row.days_since(day) if row.last_read_on is not None else None,
                    "included_kwh_milli": row.included_kwh_milli,
                }
                for row in found.rows
            ],
        },
        body,
    )
