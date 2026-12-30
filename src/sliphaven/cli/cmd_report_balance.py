"""The end-of-month sheet: every owner's balance, and how old it is."""

from __future__ import annotations

from datetime import date

import click

from sliphaven.cli.kit import AppContext, DateParam, period_from_options, table
from sliphaven.cli.report_group import report
from sliphaven.domain.reports.statement import (
    aged_dock_balances,
    aged_owner_balances,
    aged_series,
    owner_balances,
)
from sliphaven.money import Money


@report.command("accounts")
@click.option("--month", default=None, help="Month to read, as YYYY-MM. Defaults to this one.")
@click.option("--from", "start", default=None, type=DateParam(), help="First day, inclusive.")
@click.option("--to", "end", default=None, type=DateParam(), help="Last day, inclusive.")
@click.pass_obj
def accounts(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """Every owner's balance across a window: brought forward, moved, owed.

    This is the sheet the office reads at the end of a month. Each row is one owner, and the
    closing column is the balance that owner carries into the next month, so the rows add up
    to what the marina is owed.
    """
    period = period_from_options(month, start, end)
    rows = owner_balances(context.connection, context.clock, period)
    body = (
        table(
            ["owner", "brought forward", "charged", "settled", "written off", "owed", "deposit"],
            [
                [
                    row.owner_name,
                    str(row.opening),
                    str(row.charged),
                    str(row.settled),
                    str(row.written_off),
                    str(row.closing),
                    str(row.deposit_held),
                ]
                for row in rows
            ],
        )
        if rows
        else "there are no owners on the book"
    )
    owed = Money.sum(row.closing for row in rows)
    held = Money.sum(row.deposit_held for row in rows)
    context.emit(
        {
            "from": period.start.isoformat(),
            "to": period.end.isoformat(),
            "owners": [
                {
                    "owner_id": row.owner_id,
                    "owner": row.owner_name,
                    "opening_cents": row.opening.cents,
                    "charged_cents": row.charged.cents,
                    "settled_cents": row.settled.cents,
                    "written_off_cents": row.written_off.cents,
                    "closing_cents": row.closing.cents,
                    "deposit_held_cents": row.deposit_held.cents,
                }
                for row in rows
            ],
            "owed_cents": owed.cents,
            "deposit_held_cents": held.cents,
        },
        body + f"\n{owed} owed across {len(rows)} owner(s); {held} held on deposit",
    )


@report.command("aged-trend")
@click.option(
    "--months",
    default=6,
    show_default=True,
    type=click.IntRange(1, 36),
    help="How many months the series covers, ending with this one.",
)
@click.pass_obj
def aged_trend(context: AppContext, months: int) -> None:
    """How old the marina's debt was at the end of each month.

    One month says how old the debt is; the series says whether it is getting older, which is the
    question asked when the same names keep appearing in the ninety-day column.
    """
    from sliphaven.periods import month_bounds

    today = context.clock.today()
    series = aged_series(
        context.connection,
        context.clock,
        months=months,
        ending=month_bounds(today.year, today.month),
    )
    buckets = ("0-30", "31-60", "61-90", "90+")
    body = table(
        ["month", *buckets, "owed"],
        [
            [label, *(str(values[name]) for name in buckets), str(total)]
            for label, values, total in series
        ],
    )
    context.emit(
        {
            "months": [
                {
                    "month": label,
                    "buckets_cents": {name: amount.cents for name, amount in values.items()},
                    "owed_cents": total.cents,
                }
                for label, values, total in series
            ]
        },
        body,
    )


@report.command("aged-docks")
@click.option("--month", default=None, help="Month to read, as YYYY-MM. Defaults to this one.")
@click.option("--from", "start", default=None, type=DateParam(), help="First day, inclusive.")
@click.option("--to", "end", default=None, type=DateParam(), help="Last day, inclusive.")
@click.pass_obj
def aged_docks(
    context: AppContext, month: str | None, start: date | None, end: date | None
) -> None:
    """How old each dock's debt is at the end of a window.

    A pontoon with a season of arrears is a conversation about that pontoon. Each invoice is
    aged from the day it was issued against the money that had arrived by the last day.
    """
    period = period_from_options(month, start, end)
    rows = aged_dock_balances(context.connection, context.clock, period)
    buckets = ("0-30", "31-60", "61-90", "90+")
    body = (
        table(
            ["dock", *buckets, "owed"],
            [
                [
                    row.dock_name,
                    *(str(row.buckets[name]) for name in buckets),
                    str(row.owed),
                ]
                for row in rows
            ],
        )
        if rows
        else "there are no docks on the book"
    )
    owed = Money.sum(row.owed for row in rows)
    context.emit(
        {
            "as_of": period.end.isoformat(),
            "docks": [
                {
                    "dock_id": row.dock_id,
                    "dock": row.dock_name,
                    "buckets_cents": {name: amount.cents for name, amount in row.buckets.items()},
                    "owed_cents": row.owed.cents,
                }
                for row in rows
            ],
            "owed_cents": owed.cents,
        },
        body + f"\n{period.end.isoformat()}: {owed} owed across {len(rows)} dock(s)",
    )


@report.command("aged")
@click.option("--month", default=None, help="Month to read, as YYYY-MM. Defaults to this one.")
@click.option("--from", "start", default=None, type=DateParam(), help="First day, inclusive.")
@click.option("--to", "end", default=None, type=DateParam(), help="Last day, inclusive.")
@click.pass_obj
def aged(context: AppContext, month: str | None, start: date | None, end: date | None) -> None:
    """How old the money every owner owes is, at the end of a window.

    The plain balance says who owes; this says how long they have owed it. Each invoice is
    aged from the day it was issued against the money that had actually arrived by the last
    day, so a bill raised in April and paid in May is not counted twice.
    """
    period = period_from_options(month, start, end)
    rows = aged_owner_balances(context.connection, context.clock, period)
    buckets = ("0-30", "31-60", "61-90", "90+")
    body = (
        table(
            ["owner", *buckets, "owed", "oldest"],
            [
                [
                    row.owner_name,
                    *(str(row.buckets[name]) for name in buckets),
                    str(row.owed),
                    row.oldest,
                ]
                for row in rows
            ],
        )
        if rows
        else "there are no owners on the book"
    )
    totals = {name: Money.sum(row.buckets[name] for row in rows) for name in buckets}
    footer = f"{period.end.isoformat()}: {Money.sum(totals.values())} owed, " + ", ".join(
        f"{name} {amount}" for name, amount in totals.items()
    )
    context.emit(
        {
            "as_of": period.end.isoformat(),
            "owners": [
                {
                    "owner_id": row.owner_id,
                    "owner": row.owner_name,
                    "buckets_cents": {name: amount.cents for name, amount in row.buckets.items()},
                    "owed_cents": row.owed.cents,
                    "oldest": row.oldest,
                }
                for row in rows
            ],
            "totals_cents": {name: amount.cents for name, amount in totals.items()},
            "owed_cents": Money.sum(totals.values()).cents,
        },
        body + "\n" + footer,
    )
