"""Who is on somebody else's berth, and what the yard's share of it comes to."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.domain.reports.sublets import build_holder_report, build_sublet_report


@click.command("sublets")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def sublets(context: AppContext, start: date, end: date) -> None:
    """Every sublet that touches a window, with the share the yard is owed.

    A sublet is money the marina earns without selling anything, and without this the office only
    finds out it happened when a boat nobody knows is on the mooring.
    """
    found = build_sublet_report(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["from", "to", "berth", "holder", "guest", "nights", "share"],
            [
                [
                    row.sublet.period.start.isoformat(),
                    row.sublet.period.end.isoformat(),
                    row.berth_code,
                    row.owner_name,
                    row.sublet.guest + ("" if row.sublet.live else " (cancelled)"),
                    str(row.sublet.nights),
                    str(row.sublet.share),
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} sublet(s), {found.nights} night(s), {found.worth} taken, "
        f"{found.share} of it the yard's"
        if found.rows
        else f"no berth was lent between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": found.count,
            "nights": found.nights,
            "worth_cents": found.worth.cents,
            "share_cents": found.share.cents,
            "cancelled": found.cancelled,
            "sublets": [
                {
                    "id": row.sublet.id,
                    "berth": row.berth_code,
                    "holder": row.owner_name,
                    "guest": row.sublet.guest,
                    "from": row.sublet.period.start.isoformat(),
                    "to": row.sublet.period.end.isoformat(),
                    "nights": row.sublet.nights,
                    "worth_cents": row.sublet.worth.cents,
                    "share_cents": row.sublet.share.cents,
                    "cancelled": not row.sublet.live,
                }
                for row in found.rows
            ],
        },
        body,
    )


def register(root: click.Group) -> None:
    """Attach the sublet report to the report group the other module created."""
    group = root.commands.get("report")
    if not isinstance(group, click.Group):
        raise RuntimeError("the report group has to be registered before the sublet report")
    group.add_command(sublets)
    group.add_command(sublet_holders)


@click.command("sublet-holders")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def sublet_holders(context: AppContext, start: date, end: date) -> None:
    """Who lends their berth, with the most nights first.

    A holder who lends the berth all season is running a business on the mooring the yard could have
    let itself, and the office should know before the renewal.
    """
    found = build_holder_report(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["holder", "berth", "lets", "nights", "taken", "share"],
            [
                [
                    row.owner_name,
                    row.berth_code,
                    str(row.lets),
                    str(row.nights),
                    str(row.worth),
                    str(row.share),
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} holder(s) lent a berth, {found.share} of it the yard's"
        if found.rows
        else f"nobody lent a berth between {start} and {end}"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "count": found.count,
            "share_cents": found.share.cents,
            "holders": [
                {
                    "holder": row.owner_name,
                    "berth": row.berth_code,
                    "lets": row.lets,
                    "nights": row.nights,
                    "worth_cents": row.worth.cents,
                    "share_cents": row.share.cents,
                }
                for row in found.rows
            ],
        },
        body,
    )
