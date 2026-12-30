"""Chasing an unpaid invoice: record a reminder and list who is due one."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, listing
from sliphaven.cli.report_group import report
from sliphaven.domain.reminders import DEFAULT_QUIET_DAYS, remind_plan, reminders_due
from sliphaven.store.repositories import resolve
from sliphaven.store.repositories.reminders import CHANNELS, ReminderRepository, level_name


@click.group()
def remind() -> None:
    """Write to an owner about an unpaid invoice, and see who is due one."""


def register(root: click.Group) -> None:
    root.add_command(remind, name="remind")


@remind.command("invoice")
@click.argument("invoice_id")
@click.option("--channel", required=True, type=click.Choice(CHANNELS))
@click.option("--on", "sent_on", required=True, type=DateParam())
@click.option("--note", default="", help="What was said, in a line.")
@click.pass_obj
def remind_invoice(
    context: AppContext,
    invoice_id: str,
    channel: str,
    sent_on: date,
    note: str,
) -> None:
    """Record that the office wrote to an owner about an invoice."""
    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    record = ReminderRepository(context.connection, context.clock).record(
        invoice_id=invoice.id,
        sent_on=sent_on,
        channel=channel,
        note=note,
        actor=context.require_actor(),
    )
    context.emit(
        {
            "id": record.id,
            "invoice_id": record.invoice_id,
            "number": invoice.number,
            "sent_on": record.sent_on.isoformat(),
            "channel": record.channel,
            "note": record.note,
            "level": record.level,
            "step": level_name(record.level),
        },
        f"{level_name(record.level)} notice recorded for {invoice.number} "
        f"by {record.channel} on {record.sent_on}",
    )


@remind.command("plan")
@click.argument("invoice_id")
@click.option("--channel", required=True, type=click.Choice(CHANNELS))
@click.option("--on", "sent_on", required=True, type=DateParam())
@click.option("--note", default="", help="What was said, in a line.")
@click.pass_obj
def remind_plan_command(
    context: AppContext,
    invoice_id: str,
    channel: str,
    sent_on: date,
    note: str,
) -> None:
    """Write to an owner whose payment plan has slipped.

    A plan is an agreement, so this is not the ladder's next step: it names what is behind
    and leaves the schedule alone. An owner who is keeping to the plan is not chased, and an
    invoice with no plan is reminded through ``remind invoice``.
    """
    invoice = resolve.invoice(context.connection, context.clock, invoice_id)
    made = remind_plan(
        context.connection,
        context.clock,
        invoice.id,
        channel=channel,
        sent_on=sent_on,
        note=note,
        actor=context.require_actor(),
    )
    context.emit(
        {
            "id": made.reminder.id,
            "invoice_id": made.invoice.id,
            "number": made.invoice.number,
            "sent_on": made.reminder.sent_on.isoformat(),
            "channel": made.reminder.channel,
            "note": made.reminder.note,
            "behind_cents": made.slip.cents,
            "next_due": made.view.next_due.due_on.isoformat() if made.view.next_due else None,
        },
        f"plan reminder recorded for {made.invoice.number}: {made.slip} behind",
    )


@report.command("reminders")
@click.option("--days", default=DEFAULT_QUIET_DAYS, show_default=True, type=int)
@click.option("--on", "on_day", default=None, type=DateParam(), help="Answer for a past day.")
@click.pass_obj
def report_reminders(context: AppContext, days: int, on_day: date | None) -> None:
    """Invoices that still owe money and have not been written about lately."""
    due = reminders_due(context.connection, context.clock, on=on_day, quiet_days=days)
    rows = [
        [
            item.invoice.number,
            str(item.invoice.outstanding),
            str(item.days_since_issued),
            item.last_sent.isoformat() if item.last_sent else "never",
            item.next_step,
        ]
        for item in due
    ]
    body = listing(
        ["invoice", "outstanding", "days since issued", "last reminder", "next"],
        rows,
        f"nothing to chase: no invoice has been quiet for {days} days",
    )
    context.emit(
        {
            "quiet_days": days,
            "invoices": [
                {
                    "number": item.invoice.number,
                    "outstanding_cents": item.invoice.outstanding.cents,
                    "days_since_issued": item.days_since_issued,
                    "last_reminder": item.last_sent.isoformat() if item.last_sent else None,
                    "reminders_sent": item.reminders_sent,
                    "next_step": item.next_step,
                }
                for item in due
            ],
        },
        body,
    )
