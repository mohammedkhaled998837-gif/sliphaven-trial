"""Jobs with steps still open, which is where a job gets called finished too early."""

from __future__ import annotations

import click

from sliphaven.cli.kit import AppContext, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.work_steps import build_open_steps


@report.command("open-steps")
@click.pass_obj
def open_steps(context: AppContext) -> None:
    """Jobs with a step nobody has ticked, longest-standing first.

    A pontoon job is worked through in somebody's head, the office hears "done" and closes it, and
    the painting is discovered in the spring by the owner rather than in the week by the yard. This
    is the list of jobs whose steps say they are not finished, with the first step to ask about.
    """
    found = build_open_steps(context.connection, context.clock)
    body = (
        table(
            ["opened", "job", "contractor", "steps left", "next step"],
            [
                [
                    row.order.opened_on.isoformat(),
                    row.order.summary,
                    row.order.contractor or "-",
                    str(row.remaining),
                    row.next_step,
                ]
                for row in found.rows
            ],
        )
        + f"\n{found.count} job(s) with {found.steps} step(s) left,"
        f" the oldest {found.oldest} day(s)"
        if found.rows
        else "every job with steps on it has been worked through"
    )
    context.emit(
        {
            "count": found.count,
            "steps": found.steps,
            "oldest_days": found.oldest,
            "jobs": [
                {
                    "id": row.order.id,
                    "summary": row.order.summary,
                    "status": row.order.status.value,
                    "contractor": row.order.contractor,
                    "opened_on": row.order.opened_on.isoformat(),
                    "days_open": row.days_open,
                    "remaining": row.remaining,
                    "next_step": row.next_step,
                    "steps": [
                        {
                            "id": step.id,
                            "ordinal": step.ordinal,
                            "body": step.body,
                            "done_on": None if step.done_on is None else step.done_on.isoformat(),
                        }
                        for step in row.steps
                    ],
                }
                for row in found.rows
            ],
        },
        body,
    )
