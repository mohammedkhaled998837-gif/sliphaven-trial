"""What the office did, read back as counts."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, listing, period_from_options, period_options
from sliphaven.cli.report_group import report


@report.command("audit-summary")
@period_options
@click.option("--who", "actor", default=None, help="Only this actor's work.")
@click.pass_obj
def audit_summary(
    context: AppContext,
    month: str | None,
    start: date | None,
    end: date | None,
    actor: str | None,
) -> None:
    """Who changed what in a period, counted by actor and by action.

    The audit trail read one event at a time is a trail. Read as counts it says who was working,
    what they did most of, and which day carried the most work.
    """
    from sliphaven.domain.reports.audit import build_audit_summary

    period = period_from_options(month, start, end)
    found = build_audit_summary(context.connection, context.clock, period)
    rows = [row for row in found.rows if actor is None or row.actor == actor]
    body = listing(
        ["actor", "events", "busiest action"],
        [[row.actor, str(row.events), f"{row.busiest} ({row.actions[0][1]})"] for row in rows],
        "nothing was changed in that period",
        footer=(
            f"{len(rows)} actor(s), {sum(row.events for row in rows)} event(s), "
            f"{len(found.by_day)} working day(s)"
        ),
    )
    context.emit(
        {
            "period": str(period),
            "events": sum(row.events for row in rows),
            "actors": [
                {
                    "actor": row.actor,
                    "events": row.events,
                    "actions": dict(row.actions),
                }
                for row in rows
            ],
            "by_day": dict(found.by_day),
        },
        body,
    )
