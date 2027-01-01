"""What the marina gave away this month, and what share of the bill it was."""

from __future__ import annotations

import click

from sliphaven.cli.kit import AppContext, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.leakage import KINDS, build_leakage, months_with_leakage
from sliphaven.periods import month_bounds, parse_month


@report.command("leakage")
@click.option("--month", default=None, help="Month to read, as YYYY-MM. Defaults to this one.")
@click.option("--months", default=None, type=click.IntRange(2, 24), help="Read this many months.")
@click.pass_obj
def leakage(context: AppContext, month: str | None, months: int | None) -> None:
    """What the month gave away: waivers, credit notes, write-offs and reversed payments.

    Each of the four has its own report and its own reason, and nobody adds them up. This does, and
    puts the total against what the month billed, because a marina giving away a tenth of its
    revenue should find that out before the season review rather than during it.
    """
    today = context.clock.today()
    period = parse_month(month) if month else month_bounds(today.year, today.month)
    found = build_leakage(context.connection, period=period)
    if months is not None:
        history = months_with_leakage(context.connection, since=period.start, until=period.end)
        body = table(["month", "given away"], [[name, str(amount)] for name, amount in history])
        context.emit(
            {
                "from": period.start.isoformat(),
                "to": period.end.isoformat(),
                "months": [
                    {"month": name, "given_cents": amount.cents} for name, amount in history
                ],
            },
            body,
        )
        return
    rows = [[kind, str(found.given.get(kind, found.billed.zero()))] for kind in KINDS]
    body = table(["given away", "amount"], rows)
    body += f"\ntotal {found.total} of {found.billed} billed, {found.share:.1%}" + (
        f"; the biggest is {found.worst}" if found.worst else ""
    )
    from sliphaven.domain.dials import vacant_usage

    power = vacant_usage(context.connection, "meter", period.start, period.end)
    water = vacant_usage(context.connection, "water", period.start, period.end)
    if power or water:
        body += f"\nUnoccupied use {power / 1000:.3f} kWh and {water} litres, billed to nobody"
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "vacant_kwh_milli": power,
            "vacant_litres": water,
            "given_cents": {kind: amount.cents for kind, amount in found.given.items()},
            "total_cents": found.total.cents,
            "billed_cents": found.billed.cents,
            "net_cents": found.net.cents,
            "share": str(found.share),
            "worst": found.worst,
        },
        body,
    )
