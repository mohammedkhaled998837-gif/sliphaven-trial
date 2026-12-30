"""What is wrong with the yard, and how fast it gets fixed."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.domain.reports.condition import build_age_report, build_condition_report
from sliphaven.domain.reports.finding_notes import build_chase_report
from sliphaven.domain.reports.finding_trend import build_finding_trend


@click.command("berth-condition")
@click.pass_obj
def berth_condition(context: AppContext) -> None:
    """Everything the dock walks left standing, worst first.

    The question before a season is not how many walks were done but what is still wrong and where:
    a finding standing since spring is not a maintenance item any more, it is a decision somebody
    has not made.
    """
    found = build_condition_report(context.connection, context.clock)
    body = (
        table(
            ["berth", "dock", "severity", "raised", "days", "back", "finding"],
            [
                [
                    row.berth_code,
                    row.dock_code,
                    row.finding.severity,
                    row.finding.raised_on.isoformat(),
                    str(row.finding.days_open),
                    "" if not row.finding.came_back else str(row.finding.times_back),
                    row.finding.summary,
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} finding(s) on {found.berths} berth(s), {found.urgent} urgent, "
        f"the oldest standing {found.oldest} day(s), {found.came_back} back after a fix"
        if found.rows
        else "nothing is standing on the yard"
    )
    context.emit(
        {
            "count": found.count,
            "urgent": found.urgent,
            "berths": found.berths,
            "oldest_days": found.oldest,
            "came_back": found.came_back,
            "findings": [
                {
                    "id": row.finding.id,
                    "berth": row.berth_code,
                    "dock": row.dock_code,
                    "severity": row.finding.severity,
                    "summary": row.finding.summary,
                    "raised_on": row.finding.raised_on.isoformat(),
                    "days_open": row.finding.days_open,
                    "times_back": row.finding.times_back,
                }
                for row in found.rows
            ],
        },
        body,
    )


@click.command("finding-aging")
@click.option("--from", "start", required=True, type=DateParam())
@click.option("--to", "end", required=True, type=DateParam())
@click.pass_obj
def finding_aging(context: AppContext, start: date, end: date) -> None:
    """How long findings raised in a window took to close, by severity.

    The yard's own record of how fast it fixes what it finds: an urgent finding that takes a month
    is the number to take to whoever holds the maintenance budget.
    """
    found = build_age_report(context.connection, context.clock, start=start, end=end)
    body = (
        table(
            ["severity", "closed", "still open", "average days", "oldest open"],
            [
                [
                    row.severity,
                    str(row.closed),
                    str(row.open_now),
                    f"{row.average_days:g}",
                    str(row.oldest_open),
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.closed} closed, {found.open_now} still standing"
    )
    context.emit(
        {
            "from": start.isoformat(),
            "to": end.isoformat(),
            "closed": found.closed,
            "open_now": found.open_now,
            "severities": [
                {
                    "severity": row.severity,
                    "closed": row.closed,
                    "open_now": row.open_now,
                    "average_days": row.average_days,
                    "oldest_open_days": row.oldest_open,
                }
                for row in found.rows
            ],
        },
        body,
    )


def register(root: click.Group) -> None:
    """Attach the condition reports to the report group the other module created."""
    group = root.commands.get("report")
    if not isinstance(group, click.Group):
        raise RuntimeError("the report group has to be registered before the condition reports")
    group.add_command(berth_condition)
    group.add_command(finding_aging)
    group.add_command(finding_trend)
    group.add_command(finding_chase)


@click.command("finding-trend")
@click.option("--months", default=6, show_default=True, type=click.IntRange(1, 36))
@click.pass_obj
def finding_trend(context: AppContext, months: int) -> None:
    """Findings raised against findings closed, month by month.

    One walk says what is wrong today; the months together say whether the yard is winning. A yard
    that raises nine a month and closes eight has a growing list and a season coming, and a month
    with nothing raised is not a good month if nothing was closed either: it is a month nobody
    walked the dock.
    """
    found = build_finding_trend(context.connection, context.clock, months=months)
    body = (
        table(
            ["month", "raised", "closed", "net", "urgent", "days to close"],
            [
                [
                    month.month,
                    str(month.raised),
                    str(month.closed),
                    f"{month.net:+d}",
                    str(month.urgent),
                    f"{month.average_days:g}",
                ]
                for month in found.months
            ],
        )
        + f"\n{found.raised} raised, {found.closed} closed over {len(found.months)} month(s)"
        + (", the list is growing" if found.behind else ", the list is holding")
    )
    context.emit(
        {
            "months": len(found.months),
            "raised": found.raised,
            "closed": found.closed,
            "behind": found.behind,
            "worst_month": None if found.worst is None else found.worst.month,
            "trend": [
                {
                    "month": month.month,
                    "raised": month.raised,
                    "closed": month.closed,
                    "net": month.net,
                    "urgent": month.urgent,
                    "average_days": month.average_days,
                }
                for month in found.months
            ],
        },
        body,
    )


@click.command("finding-chase")
@click.pass_obj
def finding_chase(context: AppContext) -> None:
    """The standing findings with the last thing said about each, never-chased first.

    The office rings the contractor about the cleat twice a week and writes down what came back.
    A finding with no note on it is a finding nobody has asked about since the walk, and the answer
    the owner gets at the gate is the last line on this list.
    """
    found = build_chase_report(context.connection, context.clock)
    body = (
        table(
            ["berth", "severity", "raised", "notes", "last said"],
            [
                [
                    row.berth_code,
                    row.finding.severity,
                    row.finding.raised_on.isoformat(),
                    str(row.notes),
                    "never" if row.last_note is None else row.last_note.body,
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} standing finding(s), {found.unchased} never chased,"
        f" the quietest {found.quietest} day(s)"
        if found.rows
        else "nothing is standing on the yard"
    )
    context.emit(
        {
            "count": found.count,
            "unchased": found.unchased,
            "quietest_days": found.quietest,
            "findings": [
                {
                    "id": row.finding.id,
                    "berth": row.berth_code,
                    "severity": row.finding.severity,
                    "notes": row.notes,
                    "last_note": None if row.last_note is None else row.last_note.body,
                    "days_since": row.days_since,
                }
                for row in found.rows
            ],
        },
        body,
    )
