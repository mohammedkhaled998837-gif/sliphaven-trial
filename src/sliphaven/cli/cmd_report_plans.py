"""The book of payment plans, as a report over the marina rather than a payment command."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.plans import build_plan_report, late_plans
from sliphaven.money import Money


@report.command("plans")
@click.option("--on", "on_day", default=None, type=DateParam(), help="Answer for a past day.")
@click.pass_obj
def report_plans(context: AppContext, on_day: date | None) -> None:
    """Every payment plan on the book, most behind first.

    A plan is only worth writing down if somebody reads it: this is the list the
    office works through when it chases money, with what should have come in by that
    day, what has, and which instalment is next.
    """
    on = on_day or context.clock.today()
    found = build_plan_report(context.connection, context.clock, on=on)
    rows = [
        [
            row.number,
            row.owner_name,
            str(row.view.paid),
            str(row.view.due_by_now),
            str(row.view.behind),
            row.view.next_due.due_on.isoformat() if row.view.next_due else "last one",
        ]
        for row in found.rows
    ]
    body = (
        table(["invoice", "owner", "paid", "due by then", "behind", "next"], rows)
        if rows
        else ("no payment plan is on the book")
    )
    footer = (
        f"{len(found.rows)} plan(s) on {on}: {found.due_total} due by then, "
        f"{len(found.behind)} behind by {found.behind_total}"
    )
    context.emit(
        {
            "on": on.isoformat(),
            "plans": [
                {
                    "invoice": row.number,
                    "owner": row.owner_name,
                    "paid_cents": row.view.paid.cents,
                    "due_cents": row.view.due_by_now.cents,
                    "behind_cents": row.view.behind.cents,
                    "on_track": row.view.on_track,
                    "next_due": None
                    if row.view.next_due is None
                    else row.view.next_due.due_on.isoformat(),
                }
                for row in found.rows
            ],
            "due_cents": found.due_total.cents,
            "behind_cents": found.behind_total.cents,
            "behind_count": len(found.behind),
        },
        body + "\n" + footer,
    )


@report.command("plan-late")
@click.option("--on", "on_day", default=None, type=DateParam(), help="Answer for this day.")
@click.pass_obj
def plan_late(context: AppContext, on_day: date | None) -> None:
    """Plans behind schedule, the longest wait first.

    A plan that has slipped is a conversation rather than a debt to chase, so the list says how
    many instalments were met, how much is behind and how late the oldest unmet one is.
    """
    on = on_day or context.clock.today()
    report_of_plans = build_plan_report(context.connection, context.clock, on=on)
    rows = late_plans(report_of_plans)
    body = (
        table(
            ["owner", "invoice", "met", "of", "behind", "days late"],
            [
                [
                    row.owner_name,
                    row.invoice_number,
                    str(row.met),
                    str(row.instalments),
                    str(row.behind),
                    str(row.days_late),
                ]
                for row in rows
            ],
        )
        if rows
        else "every plan on the book is being kept to"
    )
    context.emit(
        {
            "on": on.isoformat(),
            "plans": [
                {
                    "owner": row.owner_name,
                    "invoice": row.invoice_number,
                    "met": row.met,
                    "instalments": row.instalments,
                    "behind_cents": row.behind.cents,
                    "days_late": row.days_late,
                }
                for row in rows
            ],
            "behind_cents": Money.sum(row.behind for row in rows).cents,
        },
        body + f"\n{Money.sum(row.behind for row in rows)} behind across {len(rows)} plan(s)",
    )
