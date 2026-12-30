"""One sitting at the desk, working the whole chase list."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.domain.chase_run import LONGEST_RUN, run_chase
from sliphaven.domain.reminders import DEFAULT_QUIET_DAYS
from sliphaven.store.repositories.reminders import LADDER


def register(root: click.Group) -> None:
    """Attach the chase run to the remind group the other module created."""
    group = root.commands.get("remind")
    if not isinstance(group, click.Group):
        raise RuntimeError("the remind group has to be registered before its batch")
    group.add_command(batch)


@click.command("batch")
@click.option("--channel", required=True, type=click.Choice(("email", "phone", "post", "sms")))
@click.option("--on", "sent_on", default=None, type=DateParam(), help="Defaults to today.")
@click.option("--note", default="", help="What was said, in a line.")
@click.option(
    "--quiet-days",
    default=DEFAULT_QUIET_DAYS,
    show_default=True,
    type=click.IntRange(1, 120),
    help="How long an invoice has to have been quiet.",
)
@click.option("--limit", default=LONGEST_RUN, show_default=True, type=click.IntRange(1, 200))
@click.option("--dry-run", is_flag=True, help="Show who would be written to, write nothing.")
@click.pass_obj
def batch(
    context: AppContext,
    channel: str,
    sent_on: date | None,
    note: str,
    quiet_days: int,
    limit: int,
    dry_run: bool,
) -> None:
    """Write to every invoice due a reminder, at the step each one has reached.

    The office opens the chase list once a week and writes to everybody on it. Recording that as
    twenty separate commands is twenty chances to stop halfway and leave the list out of step with
    what actually went out. An invoice whose ladder is finished is named rather than written to: a
    fourth letter is not a fourth warning, it is a decision nobody made.
    """
    today = sent_on or context.clock.today()
    found = run_chase(
        context.connection,
        context.clock,
        on=today,
        channel=channel,
        note=note,
        quiet_days=quiet_days,
        actor=context.require_actor(),
        dry_run=dry_run,
        limit=limit,
    )
    body = (
        table(
            ["invoice", "step", "owed"],
            [[item.number, item.step, str(item.owner_owed)] for item in found.written],
        )
        if found.written
        else "nobody is due a reminder"
    )
    if found.exhausted:
        body += "\nthe ladder is finished on: " + ", ".join(
            item.invoice.number for item in found.exhausted
        )
    if found.written:
        body += f"\n{found.count} letter(s) recorded, {found.owed} owed across them" + (
            " (dry run)" if dry_run else ""
        )
    context.emit(
        {
            "on": today.isoformat(),
            "channel": found.channel,
            "dry_run": dry_run,
            "count": found.count,
            "owed_cents": found.owed.cents,
            "by_step": found.by_step(),
            "steps": list(LADDER),
            "written": [
                {
                    "invoice": item.invoice_id,
                    "number": item.number,
                    "step": item.step,
                    "owed_cents": item.owner_owed.cents,
                    "reminder": None if item.reminder is None else item.reminder.id,
                }
                for item in found.written
            ],
            "exhausted": [item.invoice.number for item in found.exhausted],
        },
        body,
    )
