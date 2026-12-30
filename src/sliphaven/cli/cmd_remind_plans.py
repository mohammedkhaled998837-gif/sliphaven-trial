"""One sitting at the desk, writing to the owners whose plans have slipped."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.domain.plan_run import LONGEST_RUN, run_plan_chase


def register(root: click.Group) -> None:
    """Attach the plan run to the remind group the other module created."""
    group = root.commands.get("remind")
    if not isinstance(group, click.Group):
        raise RuntimeError("the remind group has to be registered before its plan run")
    group.add_command(plans)


@click.command("plans")
@click.option("--channel", required=True, type=click.Choice(("email", "phone", "post", "sms")))
@click.option("--on", "sent_on", default=None, type=DateParam(), help="Defaults to today.")
@click.option("--note", default="", help="What was said, in a line.")
@click.option("--limit", default=LONGEST_RUN, show_default=True, type=click.IntRange(1, 100))
@click.option("--dry-run", is_flag=True, help="Show who would be written to, write nothing.")
@click.pass_obj
def plans(
    context: AppContext,
    channel: str,
    sent_on: date | None,
    note: str,
    limit: int,
    dry_run: bool,
) -> None:
    """Write to every plan that is behind, in one sitting.

    A plan that is behind gets a letter naming the instalment that slipped, not the chase ladder's
    next step. Owners keeping to the schedule are left alone: chasing somebody who is paying teaches
    them to stop answering. `--dry-run` shows who would be written to.
    """
    today = sent_on or context.clock.today()
    found = run_plan_chase(
        context.connection,
        context.clock,
        on=today,
        channel=channel,
        note=note,
        actor=context.require_actor(),
        dry_run=dry_run,
        limit=limit,
    )
    body = (
        table(
            ["invoice", "behind"],
            [[item.number, str(item.slip)] for item in found.written],
        )
        if found.written
        else "every plan on the book is keeping to its schedule"
    )
    if found.written:
        body += f"\n{found.count} plan(s) written to, {found.behind} behind across them" + (
            " (dry run)" if dry_run else ""
        )
    context.emit(
        {
            "on": today.isoformat(),
            "channel": found.channel,
            "dry_run": dry_run,
            "count": found.count,
            "behind_cents": found.behind.cents,
            "on_track": found.on_track,
            "written": [
                {
                    "invoice": item.invoice_id,
                    "number": item.number,
                    "behind_cents": item.slip.cents,
                    "reminder": item.reminder_id,
                }
                for item in found.written
            ],
        },
        body,
    )
